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
    assert driver.NEWS_PACK_FILENAME == news_pack.NEWS_PACK_FILENAME
    assert driver.NEWS_PACK_SEALED_NAME == news_pack.NEWS_PACK_SEALED_NAME
    assert driver.PRIOR_PREFIX == changes.PRIOR_PREFIX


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
    pins = set() if fault == "module" else {path}
    _assert_refused(root, monkeypatch, block, item, pins)


def test_h1_news_pack_requires_matching_pinned_bytes(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    pack = root / news_pack.NEWS_PACK_FILENAME
    pack.write_bytes(b'{"items": []}')
    workflow = {
        "sources": {
            news_pack.NEWS_PACK_SEALED_NAME: {
                "path": f"inputs/{news_pack.NEWS_PACK_SEALED_NAME}",
                "sha256": hashlib.sha256(b'{"items": ["different pack"]}').hexdigest(),
            },
        },
    }
    (root / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
    name = news_pack.NEWS_PACK_VIEW_NAME
    path = root / "inputs" / name
    path.parent.mkdir()
    path.write_bytes(b'{"items": ["different pack"]}')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    item = driver.BundleInput("Source", path, name, digest)
    block, _ = _request_fixture(root, "CP-NEWS", item, sources={name: digest})
    _assert_refused(root, monkeypatch, block, item, {pack})


@pytest.mark.parametrize("fault", ["second-folder", "unlisted-source", "missing-workflow"])
def test_h1b_changes_pack_requires_named_prior_inputs(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    prior_source = "prior/CP-1.md"
    prior_raw = b"# Fundamental credit\n"
    prior_path = root / "older" / "CP-1.md"
    prior_path.parent.mkdir()
    prior_path.write_bytes(prior_raw)
    prior_digest = hashlib.sha256(prior_raw).hexdigest()
    workflow = {
        "prior": {"folder": "older"},
        "prior_runs": [{"folder": "older"}],
        "sources": {prior_source: {"path": "older/CP-1.md", "sha256": prior_digest}},
    }
    if fault == "second-folder":
        workflow["prior_runs"].append({"folder": "another"})
    if fault != "missing-workflow":
        (root / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")

    raw = b'{"changes": []}'
    digest = hashlib.sha256(raw).hexdigest()
    path = root / "inputs" / digest
    path.parent.mkdir()
    path.write_bytes(raw)
    sources = {changes.PACK_NAME: digest}
    if fault != "unlisted-source":
        sources[prior_source] = prior_digest
    item = driver.BundleInput("Source", path, changes.PACK_NAME, digest)
    block, _ = _request_fixture(root, "CP-8", item, sources=sources)
    if prior_source in sources:
        block += f"Source: {prior_source} sha256 {prior_digest} at {prior_path}\n"
    _assert_refused(root, monkeypatch, block, item, {prior_path})


@pytest.mark.parametrize(
    "fault",
    [
        "workflow",
        "request-name",
        "request-digest",
        "other-folder",
        "rejected",
        "review-digest",
        "no-review",
    ],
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
    if fault != "no-review":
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


def _uncovered(first, rereads):
    pending = []
    driver._watch_output(first, pending)
    for reread in rereads:
        driver._watch_output(reread, pending)
    return sum(span.uncovered.count(1) for span in pending)


def test_m3_a_repetitive_chunks_cover_the_complete_span():
    line = b"evidence " + b"x" * 70 + b"\n"
    assert _uncovered(line * 1000, [line * 100] * 10) == 0


def test_m3_c_superset_reread_covers_the_original_suffix():
    original = b"".join(f"{index:05} ".encode() + b"y" * 73 + b"\n" for index in range(300))
    extra = b"".join(f"{index:05} ".encode() + b"z" * 73 + b"\n" for index in range(300, 320))
    assert (
        _uncovered(original, [original[:8000], original[8000:16000], original[16000:] + extra]) == 0
    )


def test_m3_d_short_outputs_leave_the_span_uncovered():
    original = b"".join(f"{index:05} ".encode() + b"y" * 73 + b"\n" for index in range(300))
    assert _uncovered(original, [b"0\n", b"\n", b"y\n"] * 50) == 15840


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


def test_lb_bundle_refusal_logs_codex_was_not_called(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    path = root / "unpinned.txt"
    raw = b"Unapproved source.\n"
    path.write_bytes(raw)
    item = driver.BundleInput("Source", path, path.name, hashlib.sha256(raw).hexdigest())
    block, _ = _request_fixture(root, "CP-0", item)
    _assert_refused(root, monkeypatch, block, item, set())
    (record,) = jsonl(root / "logs" / "driver-log.jsonl")
    assert record["events_file"] is None
    assert record["observed_route_source"] == "unknown: codex not called"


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


def test_distinct_short_rereads_clear_truncation():
    rows = [f"{index:04d},value-12345678\n".encode() for index in range(550)]
    pending = []
    driver._watch_output(b"".join(rows), pending)
    assert pending

    for row in rows[204:346]:
        driver._watch_output(row, pending)

    assert not pending, "unique 20-byte rereads left the omitted rows hidden"


def test_covered_head_match_does_not_hide_overhanging_tail():
    repeated = b"".join(f"{index:063d}\n".encode() for index in range(72))
    bridge = b"".join(f"{index:063d}\n".encode() for index in range(72, 88))
    reread = repeated + bridge[:64]
    pending = []
    driver._watch_output(repeated + bridge + repeated, pending)
    driver._watch_output(reread, pending)
    driver._watch_output(bridge, pending)
    assert pending

    # The last command extends past the original output, repeating the earlier read.
    driver._watch_output(reread, pending)

    assert not pending, "the covered head match hid the reread of the omitted tail"


def test_handoff_can_use_acceptance_of_identical_bytes_from_another_attempt(tmp_path):
    run = tmp_path.resolve()
    attempts = run / "requests" / "CP-0"
    first = attempts / ("a" * 64)
    second = attempts / ("b" * 64)
    data = b"# CP-0\n\nIssuer evidence handoff.\n"
    digest = hashlib.sha256(data).hexdigest()
    for folder in (first, second):
        folder.mkdir(parents=True)
        (folder / "1.response.md").write_bytes(data)
    (first / "1.review.json").write_text(
        json.dumps({"response_sha256": digest, "issues": ["Missing Basis"]}), encoding="utf-8"
    )
    accepting = second / "1.review.json"
    accepting.write_text(json.dumps({"response_sha256": digest, "issues": []}), encoding="utf-8")
    item = driver.BundleInput("Handoff", first / "1.response.md", "CP-0", digest)
    answer = run / "requests" / "CP-1" / ("c" * 64) / "1.response.md"
    request = driver.Request("CP-1", 1, answer, [item], [], {"handoffs": {"CP-0": digest}})

    pages = driver._bundle_file(item, set(), run / "bundle", request)
    assert pages[0][0].read_bytes() == data

    accepting.unlink()
    with pytest.raises(ValueError, match="outside pinned files or run-local inputs"):
        driver._bundle_file(item, set(), run / "refused", request)


@pytest.mark.parametrize("name", ["changes.json", "news_pack_view.json"])
def test_pinned_source_can_share_a_derived_name_in_another_module(tmp_path, name):
    run = tmp_path.resolve()
    path = run / name
    data = b'{"period": "FY2025"}'
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    item = driver.BundleInput("Source", path, name, digest)
    answer = run / "requests" / "CP-1" / ("a" * 64) / "1.response.md"
    request = driver.Request("CP-1", 1, answer, [item], [], {"sources": {name: digest}})

    pages = driver._bundle_file(item, {path}, run / "bundle", request)
    assert pages[0][0].read_bytes() == data

    with pytest.raises(ValueError, match="outside pinned files or run-local inputs"):
        driver._bundle_file(item, set(), run / "refused", request)


@pytest.mark.parametrize(
    ("name", "module"), [("changes.json", "CP-8"), ("news_pack_view.json", "CP-NEWS")]
)
@pytest.mark.parametrize("invalid", ["path", "digest", "record"])
def test_derived_source_does_not_fall_back_to_pins(tmp_path, name, module, invalid):
    run = tmp_path.resolve()
    data = b"{}"
    digest = hashlib.sha256(data).hexdigest()
    filename = digest if module == "CP-8" else name
    path = run / "inputs" / (filename if invalid != "path" else "wrong.json")
    path.parent.mkdir()
    path.write_bytes(data)
    item = driver.BundleInput("Source", path, name, digest)
    sources = {} if invalid == "record" else {name: "0" * 64 if invalid == "digest" else digest}
    answer = run / "requests" / module / ("a" * 64) / "1.response.md"
    request = driver.Request(module, 1, answer, [item], [], {"sources": sources})

    with pytest.raises(ValueError, match="outside pinned files or run-local inputs"):
        driver._bundle_file(item, {path}, run / "refused", request)
