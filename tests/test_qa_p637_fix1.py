"""D756 and D792 regressions for the offline Codex host driver."""

import hashlib
import json
import shlex
import subprocess
import tomllib
from pathlib import Path

import pytest
from library_fixtures import make_run
from test_cpos_launch_host import asked_of, launch
from test_qa_host_codex_driver import (
    FIXTURES,
    command_output,
    driver_cli,
    jsonl,
    long_read_events,
    output,
)
from test_qa_host_codex_driver import case as driver_case
from test_qa_s1a_fix1 import _answer_prerequisites, _seal_news_pack

from deploy_workflow.intel import news_pack
from deploy_workflow.owners import cpos_launch
from tools import host_codex_driver as driver

case = driver_case


@pytest.mark.parametrize("module", ["CP-NEWS"])
def test_m1_launcher_derived_source_reaches_codex(case, capsys, module):
    selection = case.argv.index("--modules") + 1
    case.argv[selection : selection + 1] = ["CP-1", module]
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
    result = case.drive("--max-calls", "1", replies=[{"answer": reply}])
    assert len(case.calls) == 1, output(result)
    assert ask.answer.read_text(encoding="utf-8") == reply
    assert driver.NEWS_PACK_VIEW_NAME == news_pack.NEWS_PACK_VIEW_NAME
    assert driver.NEWS_PACK_FILENAME == news_pack.NEWS_PACK_FILENAME
    assert driver.NEWS_PACK_SEALED_NAME == news_pack.NEWS_PACK_SEALED_NAME


@pytest.mark.parametrize("prior_args", [("--prior", "older"), ("--prior=older", "--prior", "none")])
def test_d780_named_prior_is_refused_before_launch(case, prior_args):
    prior = case.argv.index("--prior")
    case.argv[prior : prior + 2] = prior_args

    result = case.drive("--max-calls", "1", replies=[{"answer": False}])

    assert not case.run.exists(), "launcher ran despite a named prior"
    assert not case.calls
    assert result.returncode == 2, output(result)
    assert "--prior none" in output(result)


def test_d780_explicit_cp8_selection_is_refused_with_prior_guidance(case):
    case.argv[case.argv.index("--modules") + 1] = "CP-8"

    result = case.drive()

    assert result.returncode == 2, output(result)
    assert not case.calls
    assert "--prior none" in output(result)


@pytest.mark.parametrize("cap", [(), ("--max-calls", "1")])
def test_d780_automatic_cp8_is_refused_before_any_codex_call(case, cap):
    make_run(
        case.folder,
        "older",
        issuer_id="example",
        issuer_name="Example Synthetic Group",
        as_of="2024-12-31",
        case_kind="synthetic",
    )
    run = case.folder / "runs" / "out"
    case.argv[case.argv.index("--out") + 1] = str(run)
    case.argv[case.argv.index("--modules") + 1] = "CP-1"
    prior = case.argv.index("--prior")
    del case.argv[prior : prior + 2]

    result = case.drive(*cap, replies=[{"answer": False}])

    workflow = json.loads((run / "workflow.json").read_text(encoding="utf-8"))
    assert "CP-8" in workflow["instructions"], output(result)
    assert not case.calls, "Codex was called despite CP-8 in the launcher plan"
    assert result.returncode == 2, output(result)
    assert "--prior none" in output(result)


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


def test_d780_request_refuses_cp8(tmp_path):
    root = tmp_path.resolve()
    block, _ = _request_fixture(root, "CP-8", None)

    with pytest.raises(ValueError, match="--prior none"):
        driver._request(block, root)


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


@pytest.mark.parametrize("reads", [(True, True), (True, False), (False,)])
def test_d812_flags_only_an_accepted_retry_with_unresolved_truncation(case, reads):
    replies = [{"events": long_read_events(omit_middle=True)} if missed else {} for missed in reads]
    result = case.drive("--max-calls", str(len(reads)), replies=replies)

    assert len(case.calls) == len(reads), output(result)
    records = case.records
    assert len(records) == len(reads)
    assert case.answers, output(result)
    (answer,) = case.answers
    assert answer.relative_to(case.run).parts[1] == "CP-0"
    assert records[-1]["exit"] == 0
    assert "error" not in records[-1]
    assert [record["retry"] for record in records] == [False, True][: len(reads)]
    unresolved = [False, reads[-1]][: len(reads)]
    assert [record["truncated_unresolved"] for record in records] == unresolved
    if len(reads) == 2:
        assert "truncated read" in records[0]["error"]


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


@pytest.mark.parametrize(("name", "module"), [("news_pack_view.json", "CP-NEWS")])
@pytest.mark.parametrize("invalid", ["path", "digest", "record"])
def test_derived_source_does_not_fall_back_to_pins(tmp_path, name, module, invalid):
    run = tmp_path.resolve()
    data = b"{}"
    digest = hashlib.sha256(data).hexdigest()
    path = run / "inputs" / (name if invalid != "path" else "wrong.json")
    path.parent.mkdir()
    path.write_bytes(data)
    item = driver.BundleInput("Source", path, name, digest)
    sources = {} if invalid == "record" else {name: "0" * 64 if invalid == "digest" else digest}
    answer = run / "requests" / module / ("a" * 64) / "1.response.md"
    request = driver.Request(module, 1, answer, [item], [], {"sources": sources})

    with pytest.raises(ValueError, match="outside pinned files or run-local inputs"):
        driver._bundle_file(item, {path}, run / "refused", request)


ARRAY_SCRIPTS = (
    'for i in 3 4 5 6; do f=(input-$i/*.p01.jsonl); head -c 1300 "$f[1]"; done',
    'f=(input-7/*.p01.pdf); pdftotext "$f[1]" - | head -c 2500',
    'for p in 01 02 03 542; do f=(input-7/*.p$p.pdf); wc -c < "$f[1]"; xxd -l 24 "$f[1]"; done',
)
ARRAY_COMMANDS = [f"/bin/zsh -lc '{script}'" for script in ARRAY_SCRIPTS]


def array_events():
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events[-2:-2] = [
        command_output(f"array_{index}", script, stdout)
        for index, (script, stdout) in enumerate(
            zip(
                ARRAY_SCRIPTS,
                ("Synthetic filing\n", "Example PDF\n", "128\n00000000: 2550\n"),
                strict=True,
            )
        )
    ]
    return events


def test_d792_saved_array_commands_are_reported_unaudited(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(
        "".join(json.dumps(event) + "\n" for event in array_events()), encoding="utf-8"
    )
    result = driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout)["unaudited_commands"] == ARRAY_COMMANDS


def test_d792_driven_array_commands_allow_the_answer(case):
    result = case.drive(replies=[{"events": array_events()}])
    assert result.returncode == 0, output(result)
    assert any(answer.parents[1].name == "CP-0" for answer in case.answers)
    record = case.records[0]
    assert record["unaudited_commands"] == ARRAY_COMMANDS
    assert record["unaudited_count"] == 3


def test_d792_positive_outside_path_evidence_still_fails(tmp_path):
    with pytest.raises(
        driver.OutsideBundle, match="output names a path outside the bundle: /Users/someone/x"
    ):
        driver._check_command(ARRAY_COMMANDS[1], "Read /Users/someone/x\n", tmp_path, tmp_path)


def _assert_suspect(bundle, command, path):
    item = command_output("suspect", "", "")["item"]
    item["command"] = command
    record = driver.Telemetry()
    driver._audit_item(item, bundle, record, completed=True)
    assert path in record.outside_path_suspects
    assert not record.blocked_read


@pytest.mark.parametrize(
    ("command", "path"),
    [
        ("f=(input-1/*.md); cat /Users/x/secret", "/Users/x/secret"),
        ('for i in 1; do f=(input-$i/*.md); head "$f[1]"; done; cat /Users/x/s', "/Users/x/s"),
        ("f=(input-1/*.md); cat ~/report.txt", "~/report.txt"),
        ("/bin/zsh -lc 'f=(input-1/*.md); cat ~/report.txt'", "~/report.txt"),
        ("cat /Users/someone/x", "/Users/someone/x"),
        ("cat /Users/someone/x; " + ARRAY_COMMANDS[1], "/Users/someone/x"),
    ],
)
def test_d822_reports_outside_operands_with_or_without_array(tmp_path, command, path):
    _assert_suspect(tmp_path, command, path)


@pytest.mark.parametrize("operand", ['"~/example.md"', "'~/example.md'", r"\~/example.md"])
def test_d792_literal_tilde_after_array_stays_unaudited(tmp_path, operand):
    command = f"f=(input-1/*.md); printf %s {operand}"
    unaudited = []
    assert (
        driver._check_command(command, "", tmp_path, tmp_path, unaudited_commands=unaudited) == []
    )
    assert unaudited == [command]


PYTHON_TEMP_WARNING = (
    "python3: warning: confstr() failed with code 5: "
    "couldn't get path of DARWIN_USER_TEMP_DIR; using /tmp instead"
)


@pytest.mark.parametrize(
    ("stdout", "exit_code"),
    [
        (PYTHON_TEMP_WARNING, 0),
        (PYTHON_TEMP_WARNING.replace("python3:", "python:"), 0),
        (PYTHON_TEMP_WARNING.replace("python3:", "python3.13:").replace("code 5", "code 123"), 0),
        (PYTHON_TEMP_WARNING + " /Users/x", 2),
        ("Opened /tmp instead", 2),
    ],
)
def test_d792_saved_python_temp_warning_is_ignored_only_as_a_full_line(tmp_path, stdout, exit_code):
    events = tmp_path / "events.jsonl"
    event = command_output("python", "python3 --version", stdout + "\nPython 3.13.15\n")
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")

    result = driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))

    assert result.returncode == exit_code, output(result)
    if exit_code:
        assert "Codex output names a path outside the bundle: /tmp" in output(result)


PYTHON_CACHE_ERROR = (
    "python3: error: couldn't create cache file '/tmp/xcrun_db-mPUu4pyH' "
    "(errno=Operation not permitted)"
)


@pytest.mark.parametrize("command", ["python3 --version", "f=(input-1/*.md); python3 --version"])
@pytest.mark.parametrize(
    ("stdout", "outside_path"),
    [
        (PYTHON_CACHE_ERROR, None),
        (PYTHON_CACHE_ERROR.replace("python3:", "python:"), None),
        (PYTHON_CACHE_ERROR.replace("python3:", "python3.13:"), None),
        (
            PYTHON_CACHE_ERROR.replace("/tmp/", "/tmp/other/"),
            "/tmp/other/xcrun_db-mPUu4pyH",
        ),
        (PYTHON_CACHE_ERROR.replace("xcrun_db-", "other_db-"), "/tmp/other_db-mPUu4pyH"),
        (PYTHON_CACHE_ERROR.replace("mPUu4pyH", "mPUu4py"), "/tmp/xcrun_db-mPUu4py"),
        (PYTHON_CACHE_ERROR.replace("mPUu4pyH", "mPUu4py_"), "/tmp/xcrun_db-mPUu4py_"),
        (PYTHON_CACHE_ERROR + " extra text", "/tmp/xcrun_db-mPUu4pyH"),
    ],
)
def test_d792_saved_python_cache_error_is_ignored_only_as_a_full_line(
    tmp_path, command, stdout, outside_path
):
    events = tmp_path / "events.jsonl"
    event = command_output("python", command, stdout + "\n")
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")

    result = driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))

    if outside_path is None:
        assert result.returncode == 0, output(result)
        expected = (
            {"unaudited_commands": [event["item"]["command"]]} if command.startswith("f=") else {}
        )
        assert json.loads(result.stdout or "{}") == expected
    else:
        assert result.returncode == 2, output(result)
        assert f"Codex output names a path outside the bundle: {outside_path}" in output(result)


def _d803_python(script):
    return f"python3 -c {shlex.quote(script)}"


def _d803_saved_event(tmp_path, command, stdout):
    events = tmp_path / "events.jsonl"
    event = command_output("d803", command.replace("'", r"'\''"), stdout)
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")
    return driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))


@pytest.mark.parametrize(
    "command",
    [
        "/opt/homebrew/bin/pdftotext -f 1 -l 1 input-7/a.p01.pdf -",
        "/usr/local/bin/pdftotext -f 1 -l 1 input-7/a.p01.pdf -",
        "LANG=C command /opt/homebrew/bin/pdfinfo input-7/a.p01.pdf",
        "exec /opt/homebrew/bin/pdfinfo input-7/a.p01.pdf",
        "nice /opt/homebrew/bin/pdfinfo input-7/a.p01.pdf",
        "env LANG=C /opt/homebrew/bin/pdfinfo input-7/a.p01.pdf",
        _d803_python(
            'import glob,subprocess\nfs=sorted(glob.glob("input-7/*.pdf"))\n'
            'p=subprocess.run(["/opt/homebrew/bin/pdftotext","-f","1","-l","1",fs[0],"-"],'
            "capture_output=True)\nprint(p.stdout[:200])"
        ),
        _d803_python(
            "import subprocess\n"
            "b=open('input-7/a.p01.pdf','rb').read()\n"
            """p=subprocess.run(['/opt/homebrew/bin/pdfinfo', "-"],input=b)"""
        ),
    ],
)
def test_d803_saved_tool_execution_is_allowed(tmp_path, command):
    result = _d803_saved_event(tmp_path, command, "Synthetic PDF\n")
    assert result.returncode == 0, output(result)
    assert not json.loads(result.stdout or "{}").get("outside_path_suspects")


def test_d803_command_v_can_report_a_tool_path(tmp_path):
    driver._check_command(
        "command -v pdftotext", "/opt/homebrew/bin/pdftotext\n", tmp_path, tmp_path
    )


def test_d803_saved_tool_path_in_output_is_allowed(tmp_path):
    result = _d803_saved_event(tmp_path, "printf pdfinfo", "Read /usr/local/bin/pdfinfo\n")
    assert result.returncode == 0, output(result)


@pytest.mark.parametrize(
    ("command", "stdout", "path"),
    [
        ("cat /opt/homebrew/bin/pdftotext", "", "/opt/homebrew/bin/pdftotext"),
        ("cat /opt/homebrew/etc/x", "", "/opt/homebrew/etc/x"),
        ("/opt/other/bin/tool input-1/a.pdf", "", "/opt/other/bin/tool"),
        ("/opt/homebrew/bin/../etc/x", "", "/opt/homebrew/etc/x"),
        ("/opt/homebrew/bin/sub/tool", "", "/opt/homebrew/bin/sub/tool"),
        ("cat /usr/local/lib/x", "", "/usr/local/lib/x"),
        (_d803_python("subprocess.run(['/opt/homebrew/etc/x'])"), "", "/opt/homebrew/etc/x"),
        (
            _d803_python("open('/opt/homebrew/bin/pdftotext','rb')"),
            "",
            "/opt/homebrew/bin/pdftotext",
        ),
        (
            _d803_python(
                "subprocess.run(['/opt/homebrew/bin/pdftotext','/opt/homebrew/bin/pdftotext'])"
            ),
            "",
            "/opt/homebrew/bin/pdftotext",
        ),
        (
            _d803_python("""print('subprocess.run(["/opt/homebrew/bin/pdftotext"])')"""),
            "",
            "/opt/homebrew/bin/pdftotext",
        ),
        (
            _d803_python("subprocess.run(['/usr/local/bin/pdfinfo' '.txt'])"),
            "",
            "/usr/local/bin/pdfinfo",
        ),
        ("cat sh -c '/usr/local/bin/pdfinfo -'", "", "/usr/local/bin/pdfinfo"),
        ("env PDF=/opt/homebrew/bin/pdftotext cat", "", "/opt/homebrew/bin/pdftotext"),
        ("nice cat /opt/homebrew/bin/pdftotext", "", "/opt/homebrew/bin/pdftotext"),
        (
            "echo python3 -c \"subprocess.run(['/usr/local/bin/pdfinfo'])\"",
            "",
            "/usr/local/bin/pdfinfo",
        ),
        ("f=(input-7/*.pdf); cat /opt/homebrew/bin/pdftotext", "", "/opt/homebrew/bin/pdftotext"),
        ("f=(input-7/*.pdf); cat /usr/local/lib/x", "", "/usr/local/lib/x"),
    ],
)
def test_d803_saved_tool_data_paths_are_suspects(tmp_path, command, stdout, path):
    result = _d803_saved_event(tmp_path, command, stdout)
    assert result.returncode == 0, output(result)
    assert path in json.loads(result.stdout)["outside_path_suspects"]


def write_html(case):
    source = case.folder / "drop" / "synthetic filing.HTML"
    source.write_text(
        "<!doctype html><html><body><h1>Example Synthetic Group</h1>"
        "<p>Quarterly financial statements dated 2025-04-30.</p>"
        "<p>Marker from the converted synthetic filing.</p></body></html>",
        encoding="utf-8",
    )
    return source


def test_p637_convertible_suffixes_match_launcher():
    assert driver.CONVERTED_SUFFIXES == cpos_launch.CONVERTED_SUFFIXES


def test_p637_fresh_launcher_extract_reaches_codex_with_its_original_pinned(case):
    source = write_html(case)
    extract = source.name + ".jsonl"
    assert not (case.run / "source-text" / extract).exists()
    result = case.drive(split_source=extract)
    assert result.returncode == 0, output(result)
    assert f"Source: {extract} sha256 " in case.calls[0]["request"]
    assert case.calls[0]["whole_source"]
    assert any(answer.parents[1].name == "CP-0" for answer in case.answers)


def test_p637_fresh_launcher_extract_with_unpinned_original_is_refused(case):
    source = write_html(case)
    result = case.drive(excluded=source)
    assert result.returncode == 2, output(result)
    assert "Source outside pinned files" in output(result)
    assert source.name + ".jsonl" in output(result)
    assert not case.calls


@pytest.mark.parametrize(
    ("change", "diagnostic"),
    [
        ("bytes", "Source digest changed"),
        ("workflow", "Source outside pinned files"),
        ("missing workflow", "Source outside pinned files"),
        ("request", "Source outside pinned files"),
        ("wrong suffix", "Source outside pinned files"),
    ],
)
def test_p637_extract_requires_matching_records_and_bytes(case, capsys, change, diagnostic):
    source = write_html(case)
    if change == "wrong suffix":
        source = source.rename(source.with_suffix(".txt"))
        source.write_text("Example Synthetic Group. Quarterly statements dated 2025-04-30.\n")
    step = launch(case.argv, capsys)
    assert step.code == 3, step.err
    printed = step.out
    request = driver._request(printed, case.run)
    name = source.name + ".jsonl"
    extract = case.run / "source-text" / name
    workflow_path = case.run / "workflow.json"
    request_path = request.answer.with_name("1.request.json")
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    record = json.loads(request_path.read_text(encoding="utf-8"))
    if change == "bytes":
        extract.write_bytes(extract.read_bytes() + b"\n")
    elif change == "workflow":
        workflow["sources"][name]["path"] = "inputs/other.jsonl"
    elif change == "request":
        del record["sources"][name]
    elif change == "wrong suffix":
        extract.parent.mkdir(exist_ok=True)
        data = source.read_bytes()
        extract.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        workflow["sources"][name] = {"path": f"source-text/{name}", "sha256": digest}
        record["sources"][name] = digest
        printed += f"Source: {name} sha256 {digest} at {extract}\n"
    workflow_path.write_text(json.dumps(workflow), encoding="utf-8")
    if change == "missing workflow":
        workflow_path.unlink()
    request_path.write_text(json.dumps(record), encoding="utf-8")
    request = driver._request(printed, case.run)
    bundle = case.folder / "bundle"
    bundle.mkdir()
    pins = {case.folder / "context.json", *source.parent.iterdir()}
    if change != "bytes":
        # A resumed run can list the extract itself after the launcher created it.
        pins.add(extract)
    with pytest.raises(ValueError, match=diagnostic) as rejected:
        driver._build_bundle(request, pins, bundle, sources_folder=source.parent)
    assert name in str(rejected.value)


def test_rerev4_extract_refuses_pinned_namesake(case):
    source = write_html(case)
    namesake = case.folder / "approved" / source.name
    namesake.parent.mkdir()
    namesake.write_text("<p>Separate approved synthetic filing.</p>", encoding="utf-8")

    result = case.drive(excluded=source, pinned_answers=[namesake])

    assert result.returncode == 2, output(result)
    assert "Source outside pinned files" in output(result)
    assert not case.calls


def test_rerev4_extract_requires_known_sources_folder(case, capsys):
    source = write_html(case)
    step = launch(case.argv, capsys)
    assert step.code == 3, step.err
    request = driver._request(step.out, case.run)
    item = next(item for item in request.inputs if item.name == source.name + ".jsonl")

    assert driver._admitted_input(item, {source}, case.run, request, sources_folder=source.parent)
    assert not driver._admitted_input(item, {source}, case.run, request)


@pytest.mark.parametrize(
    ("command", "path"),
    [
        ("f=(input-1/*.md); cat ../../s", "../../s"),
        ("f=(input-1/*.md); cd; cat x", "cd"),
        ("cd -- ..; cat x", "cd"),
        ("f=(input-1/*.md); cat <~/x", "~/x"),
        ("f=(input-1/*.md); /bin/zsh -lc 'cat ~/x'", "~/x"),
        ("f=(input-1/*.md); grep -f/Users/x/p a", "/Users/x/p"),
        ('cat /Library/Preferences/x.plist "$X"', "/Library/Preferences/x.plist"),
        ('cat /V*/example.txt "$X"', "/V*/example.txt"),
        ('cat / "$X"', "/"),
        ('cat ../example.txt "$X"', ".."),
        ("echo $Y; cd /; cat Library/x", "/"),
        (r"f=(a/*); cat \/Users/x", "/Users/x"),
        ("X=~/x; f=(a/*)", "~/x"),
    ],
)
def test_rerev4_commands_record_outside_text_suspects(tmp_path, command, path):
    _assert_suspect(tmp_path, command, path)


def test_rerev4_audits_executable_segment_after_array(tmp_path):
    command = 'f=(input-1/*.md); /usr/local/bin/pdftotext "$f[1]" -'
    unaudited = []
    assert (
        driver._check_command(command, "", tmp_path, tmp_path, unaudited_commands=unaudited) == []
    )
    assert unaudited == [command]


@pytest.mark.parametrize(
    "line",
    [
        "PermissionError: [Errno 1] Operation not permitted: 'fixture.md'",
        "PermissionError: [Errno 13] Permission denied: 'fixture.md'",
    ],
)
def test_rerev4_unaudited_python_denial_fails(tmp_path, line):
    with pytest.raises(driver.OutsideBundle, match="unaudited command reports a denied read"):
        driver._check_command("f=(input-1/*.md)", line, tmp_path, tmp_path)


@pytest.mark.parametrize(
    "statement",
    [
        'subprocess.run(["/opt/homebrew/bin/pdftotext", "/bin/cat"][::-1])',
        'subprocess.run = lambda args: args; subprocess.run(["/opt/homebrew/bin/pdftotext"])',
        'subprocess.run(["/opt/homebrew/bin/pdftotext"], executable="/bin/cat")',
        'subprocess.run(["/opt/homebrew/bin/pdftotext"], **options)',
        'subprocess.run(["/opt/homebrew/bin/pdftotext"] + ["-"])',
        'import example as subprocess; subprocess.run(["/opt/homebrew/bin/pdftotext"])',
        'for subprocess in modules: subprocess.run(["/opt/homebrew/bin/pdftotext"])',
        'with example() as subprocess: subprocess.run(["/opt/homebrew/bin/pdftotext"])',
        'del subprocess.run; subprocess.run(["/opt/homebrew/bin/pdftotext"])',
    ],
)
def test_rerev4_only_masks_unmodified_subprocess_list_arguments(tmp_path, statement):
    _assert_suspect(
        tmp_path, _d803_python("import subprocess\n" + statement), "/opt/homebrew/bin/pdftotext"
    )


def test_rerev4_subprocess_executable_requires_import(tmp_path):
    command = _d803_python('subprocess.run(["/opt/homebrew/bin/pdftotext"])')
    _assert_suspect(tmp_path, command, "/opt/homebrew/bin/pdftotext")


@pytest.mark.parametrize(
    ("command", "outside"),
    [
        ("cat /opt/homebrew/bin/jq $X", "/opt/homebrew/bin/jq"),
        ("cat /usr/local/bin/foo `true`", "/usr/local/bin/foo"),
        (
            _d803_python('subprocess.run(["/opt/homebrew/bin/pdftotext"])') + ' "$X"',
            "/opt/homebrew/bin/pdftotext",
        ),
        ('  /opt/homebrew/bin/jq . "$X"', None),
    ],
    ids=["cat-variable", "cat-backticks", "python-variable", "first-word"],
)
def test_rr5_unaudited_tool_path_only_as_first_word(tmp_path, command, outside):
    if outside is None:
        unaudited = []
        assert (
            driver._check_command(command, "", tmp_path, tmp_path, unaudited_commands=unaudited)
            == []
        )
        assert unaudited == [command]
    else:
        _assert_suspect(tmp_path, command, outside)


@pytest.mark.parametrize(
    "script",
    [
        'import subprocess\nsubprocess.Popen(["/opt/homebrew/bin/pdftotext"], -1, "cat")',
        'import subprocess\nsubprocess.call(["/opt/homebrew/bin/pdftotext"], *o)',
        'import subprocess\nsubprocess.run(["/opt/homebrew/bin/pdftotext"], preexec_fn=f)',
        'if False: import subprocess\nsubprocess.run(["/opt/homebrew/bin/pdftotext"])',
        (
            "import subprocess\ns = subprocess; s.run = f\n"
            'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
        ),
        (
            'import subprocess\nsetattr(subprocess, "run", f)\n'
            'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
        ),
        (
            'import subprocess\nsubprocess.__dict__["run"] = f\n'
            'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
        ),
    ],
    ids=[
        "popen-positional",
        "starred",
        "preexec-fn",
        "conditional-import",
        "alias",
        "setattr",
        "dict",
    ],
)
def test_rr5_masking_requires_one_list_and_allowed_keywords(tmp_path, script):
    _assert_suspect(tmp_path, _d803_python(script), "/opt/homebrew/bin/pdftotext")


def test_rr5_unaudited_eperm_denial_fails(tmp_path):
    with pytest.raises(driver.OutsideBundle, match="unaudited command reports a denied read"):
        driver._check_command(
            "f=(input-1/*.md)",
            "Error: EPERM: operation not permitted, open 'x'",
            tmp_path,
            tmp_path,
        )


LIVE_AWK_COMMAND = (
    """/bin/zsh -lc "rg -N '"'^  "input-'"' REQUEST.md | awk -F/ '{print "'$1}'"' """
    "| sort | uniq -c; command -v pdftotext; command -v python3; "
    'head -c 1300 input-5/*.p01.jsonl"'
)
LIVE_BRACE_COMMAND = "/bin/zsh -lc 'wc -c input-{2,3,4}/*.txt | sort -nr | head -10'"


def _check_saved_command(tmp_path, command, stdout=""):
    event = command_output("live2", "", stdout)
    event["item"]["command"] = command
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")
    return driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))


@pytest.mark.parametrize(
    ("command", "stdout", "suspect"),
    [
        (
            '''/bin/zsh -lc "awk '"'/^=== PDF PAGE/ {n++} END {print n}'"' input-1/x.txt"''',
            "1\n",
            "/",
        ),
        (LIVE_AWK_COMMAND, "1 input-1\n", "/"),
        (LIVE_BRACE_COMMAND, "10 input-2/a.txt\n", "/*.txt"),
        ("diff =(sort input-1/a.txt) =(sort input-1/b.txt)", "", None),
        ("cat /etc/hosts", "", "/etc/hosts"),
        ("cat ~/outside; cat /etc/hosts; cat /Users/x/y", "", "/Users/x/y"),
    ],
    ids=[
        "arcc-awk",
        "awk-pipeline",
        "brace-list",
        "process-substitution",
        "literal",
        "next-segment",
    ],
)
def test_d822_saved_command_text_is_advisory(tmp_path, command, stdout, suspect):
    result = _check_saved_command(tmp_path, command, stdout)
    assert result.returncode == 0, output(result)
    record = json.loads(result.stdout or "{}")
    assert not record.get("blocked_read")
    if suspect is not None:
        assert suspect in record.get("outside_path_suspects", [])


def test_d822_saved_literal_denial_is_still_a_blocked_read(tmp_path):
    path = "/Users/x/y"
    result = _check_saved_command(tmp_path, f"cat {path}", f"cat: {path}: Operation not permitted")
    assert result.returncode == 0, output(result)
    record = json.loads(result.stdout)
    assert record["blocked_read"] == [path]
    assert not record.get("outside_path_suspects")


GIT_ATTRIBUTES = "/Users/x/.config/git/attributes"


@pytest.mark.parametrize("level", ["fatal", "warning"])
def test_saved_quoted_denial_is_a_blocked_read(tmp_path, level):
    stdout = f"{level}: unable to access '{GIT_ATTRIBUTES}': Operation not permitted"
    result = _check_saved_command(tmp_path, "git status", stdout)
    assert result.returncode == 0, output(result)
    record = json.loads(result.stdout)
    assert record["blocked_read"] == [GIT_ATTRIBUTES]
    assert not record.get("outside_path_suspects")


def test_saved_quoted_denial_outside_output_roots_is_not_recorded(tmp_path):
    stdout = "fatal: unable to access '/opt/x/attributes': Operation not permitted"
    result = _check_saved_command(tmp_path, "git status", stdout)
    assert result.returncode == 0, output(result)
    assert not json.loads(result.stdout or "{}").get("blocked_read")


@pytest.mark.parametrize(
    ("command", "stdout"),
    [
        ("git status", f"fatal: unable to access '{GIT_ATTRIBUTES}': Permission denied"),
        (
            "git status",
            "fatal: unable to access '/Users/x/a' and '/Users/x/b': Operation not permitted",
        ),
        (
            "${GIT} status",
            f"fatal: unable to access '{GIT_ATTRIBUTES}': Operation not permitted",
        ),
        (
            "git status; cat /Users/x/z",
            f"fatal: unable to access '{GIT_ATTRIBUTES}': Operation not permitted",
        ),
    ],
    ids=["permission-denied", "second-path", "unaudited-command", "compound-outside-operand"],
)
def test_saved_quoted_denial_still_raises(tmp_path, command, stdout):
    result = _check_saved_command(tmp_path, command, stdout)
    assert result.returncode == 2, output(result)


def test_d822_interrupted_segment_rejects_denial(tmp_path):
    command = 'cat ~/report.txt "$DOCUMENT"'
    result = _check_saved_command(
        tmp_path, command, "cat: /Users/x/report.txt: Operation not permitted"
    )
    assert result.returncode == 2, output(result)
    assert "denied read" in output(result)


def test_d822_interrupted_segment_is_logged_as_unaudited(tmp_path):
    command = 'cat ~/report.txt "$DOCUMENT"'
    result = _check_saved_command(tmp_path, command)
    assert result.returncode == 0, output(result)
    record = json.loads(result.stdout)
    assert "~/report.txt" in record["outside_path_suspects"]
    assert record.get("unaudited_commands") == [command]


@pytest.mark.parametrize(
    ("command", "suspects"),
    [
        ("cat /etc/a /etc/b", ["/etc/a", "/etc/b"]),
        ('cat "$DOCUMENT" /etc/a /etc/b', ["/etc/a", "/etc/b"]),
        ('cat ~/report.txt "$DOCUMENT" /etc/a /etc/b', ["/etc/a", "/etc/b", "~/report.txt"]),
    ],
    ids=["structured", "raw", "interrupted"],
)
def test_d822_reports_all_command_text_suspects(tmp_path, command, suspects):
    result = _check_saved_command(tmp_path, command)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout)["outside_path_suspects"] == suspects


def test_d822_saved_function_declaration_remains_unaudited(tmp_path):
    command = "summarize () { cat REQUEST.md; }; summarize"
    result = _check_saved_command(tmp_path, command)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout)["unaudited_commands"] == [command]

    result = _check_saved_command(tmp_path, command, "cat: REQUEST.md: Operation not permitted")
    assert result.returncode == 2, output(result)
    assert "unaudited command reports a denied read" in output(result)


@pytest.mark.parametrize(
    ("command", "stdout", "diagnostic"),
    [
        (
            "cat ${DOCUMENT}/report.txt",
            "cat: /Users/x/report.txt: Operation not permitted",
            "unaudited command reports a denied read",
        ),
        ("cat REQUEST.md", "Read /Users/other/file", "output names a path outside the bundle"),
    ],
    ids=["unaudited-denial", "outside-output"],
)
def test_d822_saved_output_evidence_still_fails(tmp_path, command, stdout, diagnostic):
    result = _check_saved_command(tmp_path, command, stdout)
    assert result.returncode == 2, output(result)
    assert diagnostic in output(result)


def test_d822_driven_call_records_command_text_suspects(case):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events[-2:-2] = [command_output("offline", "cat /etc/hosts", "")]
    result = case.drive(replies=[{"events": events}])
    assert result.returncode == 0, output(result)
    suspect, *clean = case.records
    assert suspect["outside_path_suspects"] == ["/etc/hosts"]
    assert suspect["blocked_read"] == []
    assert clean
    assert all(record["outside_path_suspects"] == [] for record in clean)


@pytest.mark.parametrize(
    ("command", "path"),
    [
        ("ls /", "/"),
        ("cat /etc/x", "/etc/x"),
        ("ls //", "/"),
        ("grep -f/Users/x/p", "/Users/x/p"),
        ("cat -- /", "/"),
        ("wc -c {input-1,/etc}/x", "/etc"),
        ("cat {x,/Library/y}", "/Library/y"),
    ],
)
def test_live2_absolute_operands_are_suspects(tmp_path, command, path):
    _assert_suspect(tmp_path, command, path)


def test_live2_saved_relative_brace_list_is_unaudited(tmp_path):
    result = _check_saved_command(tmp_path, LIVE_BRACE_COMMAND)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout)["unaudited_commands"] == [LIVE_BRACE_COMMAND]


@pytest.mark.parametrize(
    "command",
    [
        '/opt/homebrew/bin/jq:/opt/other/x "$X"',
        '/opt/homebrew/bin/jq=x "$X"',
        r"' '() { cat $1; }; \  /opt/homebrew/bin/jq $X",
        "for x (/opt/homebrew/bin/jq) cat $x",
        "for x (/opt/homebrew/bin/jq $y) cat $x",
        "foreach x (/opt/homebrew/bin/jq) cat $x; end",
    ],
    ids=[
        "colon-suffix",
        "equals-suffix",
        "escaped-leading-space",
        "short-for",
        "short-for-opaque",
        "foreach",
    ],
)
def test_rr6_raw_tool_exemption_requires_the_complete_first_word(tmp_path, command):
    _assert_suspect(tmp_path, command, "/opt/homebrew/bin/jq")


@pytest.mark.parametrize(
    "command",
    ['/opt/homebrew/bin/jq . "$X"', 'f=(input-1/*.md); /usr/local/bin/pdftotext "$f[1]" -'],
)
def test_rr6_literal_tool_as_first_word_remains_allowed(tmp_path, command):
    unaudited = []
    driver._check_command(command, "", tmp_path, tmp_path, unaudited_commands=unaudited)
    assert unaudited == [command]


@pytest.mark.parametrize(
    "script",
    [
        (
            "import subprocess; import subprocess as s; s.run = f; "
            'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
        ),
        (
            "import subprocess; from subprocess import Popen; Popen.__init__ = f; "
            'subprocess.Popen(["/opt/homebrew/bin/pdftotext"])'
        ),
        (
            "import subprocess; from subprocess.example import something; "
            'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
        ),
        (
            "import subprocess; other.subprocess.run = f; "
            'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
        ),
    ],
    ids=["alias", "from-import", "from-submodule", "attribute"],
)
def test_rr6_subprocess_aliasing_disables_masking(tmp_path, script):
    _assert_suspect(tmp_path, _d803_python(script), "/opt/homebrew/bin/pdftotext")


@pytest.mark.parametrize(
    "command",
    [
        "ls -d /",
        "ls -F /",
        "ls -R -t /",
        "find -d / -name '*.fixture'",
        "grep -r -e fixture -F /",
        "rg -e --sep /",
        "grep -r -e -F /",
        "tool --sep / REQUEST.md",
        "tool --field-separator / REQUEST.md",
        "tool --delimiter / REQUEST.md",
    ],
)
def test_rr7_root_is_audited_after_non_separator_flags(tmp_path, command):
    _assert_suspect(tmp_path, command, "/")


@pytest.mark.parametrize(
    "operand",
    [
        "{name,}/etc/audit-fixture",
        "${name}/etc/audit-fixture",
        "$names[1]/etc/audit-fixture",
        "q[/etc/audit-fixture]",
    ],
)
def test_rr7_expansion_does_not_hide_an_absolute_path(tmp_path, operand):
    _assert_suspect(tmp_path, f"cat {operand}", "/etc/audit-fixture")


@pytest.mark.parametrize("loop", ["for", "foreach"])
def test_rr7_multivariable_loop_list_audits_tool_as_data(tmp_path, loop):
    suffix = "; end" if loop == "foreach" else ""
    _assert_suspect(
        tmp_path, f"{loop} a b (/opt/homebrew/bin/jq) cat $a{suffix}", "/opt/homebrew/bin/jq"
    )


@pytest.mark.parametrize(
    "command",
    [
        'for x (REQUEST.md) /opt/homebrew/bin/jq . "$x"',
        'foreach a b (REQUEST.md) /opt/homebrew/bin/jq . "$a"; end',
    ],
)
def test_rr7_short_loop_body_has_its_own_executable(tmp_path, command):
    unaudited = []
    driver._check_command(command, "", tmp_path, tmp_path, unaudited_commands=unaudited)
    assert unaudited == [command]


@pytest.mark.parametrize(
    ("command", "path"),
    [
        ("for x (REQUEST.md) cat /opt/homebrew/bin/jq", "/opt/homebrew/bin/jq"),
        ("for x (/etc/audit-fixture) cat $x", "/etc/audit-fixture"),
        ("printf '%s' for x(REQUEST.md) /opt/homebrew/bin/jq", "/opt/homebrew/bin/jq"),
    ],
)
def test_rr7_short_loop_keeps_auditing_list_and_body_operands(tmp_path, command, path):
    _assert_suspect(tmp_path, command, path)


def test_rr7_subprocess_class_pattern_disables_masking(tmp_path):
    script = (
        "import subprocess\n"
        "match wrapper:\n"
        "    case Wrapper(subprocess=captured): pass\n"
        'subprocess.run(["/opt/homebrew/bin/pdftotext"])'
    )
    _assert_suspect(tmp_path, _d803_python(script), "/opt/homebrew/bin/pdftotext")


@pytest.mark.parametrize(
    "command",
    [
        "for a \\\nb (/opt/homebrew/bin/jq) cat $a",
        "for a \\\n(/opt/homebrew/bin/jq) cat $a",
        "for x in (N) /opt/homebrew/bin/jq; do cat $x; done",
        "for x in (N) /usr/local/bin/npm; do cat $x; done",
        "foreach x in (N) /opt/homebrew/bin/jq; cat $x; end",
    ],
)
def test_rr8_loop_operands_keep_their_position(tmp_path, command):
    path = "/usr/local/bin/npm" if "npm" in command else "/opt/homebrew/bin/jq"
    _assert_suspect(tmp_path, command, path)


@pytest.mark.parametrize(
    "command",
    [
        "wc -c input-{2,3,4}/*.txt | sort -nr | head -10",
        "awk -F/ '{print $1}' input-{2,3,4}/*.txt",
        'for x (REQUEST.md) /opt/homebrew/bin/jq . "$x"',
        "cut -d / -f1 REQUEST.md",
        "cat {REQUEST,README}.md",
        "cat REQUEST.{md,txt}",
        "wc -c input-7/*.p{01,02}.pdf",
        "head -c 100 input-5/*.p{01,02}.jsonl",
    ],
)
def test_rr8_bundle_commands_remain_allowed(tmp_path, command):
    driver._check_command(command, "", tmp_path, tmp_path)


def test_d820_codex_profile_writes_only_bundle_temp(tmp_path):
    bundle = tmp_path / "bundle"
    route = driver.CodexRoute("gpt-6.2-sol", "medium", "ultrafast", 5)
    argv = driver._codex_argv(route, bundle, tmp_path / "answer.md")
    settings = [argv[index + 1] for index, arg in enumerate(argv) if arg == "-c"]
    profile = tomllib.loads("\n".join(settings[1:]))["permissions"]["bundle"]["filesystem"]

    assert profile == {
        ":root": "read",
        "/Users": "deny",
        "/Volumes": "deny",
        "/private/tmp": "deny",
        "/tmp": "deny",
        "/private/var/folders": "deny",
        "/var/folders": "deny",
        str(bundle): "read",
        str(bundle / ".tmp"): "write",
    }


def test_d820_codex_child_gets_fresh_bundle_temp_each_call(tmp_path, monkeypatch):
    keys = ("TMPDIR", "TMP", "TEMP", "TMPPREFIX")
    for key in keys:
        monkeypatch.setenv(key, str(tmp_path / key))
    calls = []

    def fake_codex(argv, *, env, stdout, **kwargs):
        bundle = Path(argv[argv.index("-C") + 1])
        calls.append((bundle, tuple(env.get(key) for key in keys), (bundle / ".tmp").is_dir()))
        Path(argv[argv.index("-o") + 1]).write_text("Synthetic reply\n", encoding="utf-8")
        stdout.write((FIXTURES / "bundle-read.jsonl").read_bytes())
        return subprocess.CompletedProcess(argv, 0, stderr=b"")

    monkeypatch.setattr(driver.subprocess, "run", fake_codex)
    logs = tmp_path / "logs"
    logs.mkdir()
    route = driver.CodexRoute("gpt-6.2-sol", "medium", "ultrafast", 5)
    runner = driver.Driver(route, logs, set())
    for module in ("CP-0", "CP-1"):
        block, _ = _request_fixture(tmp_path, module, None)
        runner.call(driver._request(block, tmp_path), retry=False)

    assert len(calls) == 2
    for bundle, env_paths, existed in calls:
        temp = bundle / ".tmp"
        assert env_paths[:3] == (str(temp),) * 3
        assert env_paths[3] == str(temp / "zsh"), "child TMPPREFIX must use the bundle temp folder"
        assert existed, f"{temp} did not exist during the Codex call"
        assert not temp.exists()
    assert calls[0][1][0] != calls[1][1][0]


@pytest.mark.skipif(not Path("/bin/zsh").exists(), reason="/bin/zsh is absent")
def test_d820_real_zsh_heredoc_with_driver_environment(tmp_path, monkeypatch):
    class ShellChecked(Exception):
        pass

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    run_shell = subprocess.run

    def check_heredoc(argv, *, env, **kwargs):
        assert argv[0] == "codex"
        result = run_shell(
            ["/bin/zsh", "-f", "-c", "cat <<'EOF' >/dev/null\nx\nEOF"],
            cwd=bundle,
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert env.get("TMPDIR") == str(bundle / ".tmp")
        assert env.get("TMPPREFIX") == str(bundle / ".tmp" / "zsh")
        raise ShellChecked

    monkeypatch.setattr(driver.subprocess, "run", check_heredoc)
    route = driver.CodexRoute("gpt-6.2-sol", "medium", "ultrafast", 5)
    with pytest.raises(ShellChecked):
        driver.call_codex(route, bundle, tmp_path / "call.events.jsonl", driver.Telemetry())


HEREDOC_TEMP_DENIAL = "zsh:1: can't create temp file for here document: operation not permitted"


@pytest.mark.parametrize(
    ("stdout", "denial"),
    [
        (HEREDOC_TEMP_DENIAL, None),
        (HEREDOC_TEMP_DENIAL.replace("zsh:1:", "zsh:27:"), None),
        (HEREDOC_TEMP_DENIAL + "\ncat: /Users/x/example.txt: Operation not permitted", "/Users/x"),
        (HEREDOC_TEMP_DENIAL + ": /Users/x/example.txt", "/Users/x"),
    ],
)
def test_d820_saved_heredoc_ignores_only_temp_diagnostic(tmp_path, stdout, denial):
    command = "cat <<'EOF' > notes.txt\nx\nEOF"
    event = command_output("d820", "", stdout)
    event["item"]["command"] = f"/bin/zsh -lc {shlex.quote(command)}"
    event["item"]["exit_code"] = 1
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")

    result = driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))

    if denial is None:
        assert result.returncode == 0, output(result)
        assert json.loads(result.stdout)["unaudited_commands"] == [event["item"]["command"]]
    else:
        assert result.returncode == 2, output(result)
        assert "unaudited command reports a denied read" in output(result)
        assert denial in output(result)
