"""Offline checks for the Claude host adapter and its shared launcher boundary."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from threading import Event
from typing import BinaryIO
from unittest.mock import MagicMock, Mock

import pytest

from tests.test_pdf_source_text_and_driver import Launch, _sha, _write_pdf, launch, sources
from tests.test_qa_host_codex_driver_blocks import readiness, request_block, waiting_step
from tools import host_claude_driver as claude
from tools import host_codex_driver as host

__all__ = ["launch", "sources"]

DONE_REFUSAL = (
    "Claude retry acknowledged the correction without returning the complete Markdown answer"
)
MODEL = "claude-opus-5-6"
ANSWER = "# CP-1\n\nRevenue rose.\n"
API_RETRY = {"type": "system", "subtype": "api_retry"}
OUTSIDE = "/var/private/source.md"
SUBSCRIPTION = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}
SUBSCRIPTION["subscriptionType"] = "max"


def _jsonl(*events: object) -> str:
    return "".join(json.dumps(event) + "\n" for event in events)


def _init(bundle: Path, model: str = MODEL) -> dict[str, object]:
    return {"type": "system", "subtype": "init", "model": model, "cwd": str(bundle)}


def _tool(name: str, **arguments: str) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "name": name, "input": arguments}]},
    }


def _user(content: object, metadata: object = None) -> dict[str, object]:
    return {"type": "user", "message": {"content": content}, "tool_use_result": metadata}


def _returned(content: str, metadata: object = None) -> dict[str, object]:
    return _user([{"type": "tool_result", "content": content}], metadata)


def _result(**overrides: object) -> dict[str, object]:
    usage = {"input_tokens": 51, "output_tokens": 9, "cache_read_input_tokens": 3}
    usage["cache_creation_input_tokens"] = 7
    event = {"type": "result", "subtype": "success", "is_error": False, "result": ANSWER}
    event["usage"] = usage
    return event | overrides


def test_reuses_pinned_pdf_text_staged_by_cpos(
    tmp_path: Path, sources: Path, launch: Launch
) -> None:
    raw = _write_pdf(sources, "deal.pdf")
    prepared = launch()
    run = prepared.directory.resolve()
    item = host.BundleInput("Source", (sources / "deal.pdf").resolve(), "deal.pdf", _sha(raw))
    answer = run / "requests" / "CP-1" / ("a" * 64) / "1.response.md"
    request = host.Request("CP-1", 1, answer, [item], [], {})
    bundle = tmp_path / "bundle"
    bundle.mkdir()

    claude.host._build_bundle(request, {item.path}, bundle)

    assert (bundle / "input-1" / "deal.pdf.jsonl").read_bytes() == (
        run / "source-text" / "deal.pdf"
    ).read_bytes()
    assert not (bundle / "input-1" / "deal.pdf").exists()


def test_event_scanner_and_check_events_accept_complete_stream(tmp_path: Path) -> None:
    bundle = tmp_path.resolve()
    events = bundle / "events.jsonl"
    returned = _returned("method about /home/x\n\n<system-reminder>Read only.</system-reminder>")
    trace = (_init(bundle), API_RETRY, _tool("Read", file_path="REQUEST.md"), returned, _result())
    events.write_text(_jsonl(*trace), encoding="utf-8")
    report = host.Telemetry()
    assert claude._scan_events(events, bundle, report) == ANSWER
    assert report.observed == {"model": MODEL, "cwd": str(bundle)}
    assert (report.tokens_in, report.tokens_out, report.cached_tokens_in) == (61, 9, 3)
    assert report.reconnects == 1
    assert claude.main(["--check-events", str(events), "--bundle-root", str(bundle)]) == 0


def test_event_scanner_accepts_thinking_token_telemetry(tmp_path: Path) -> None:
    bundle = tmp_path.resolve()
    events = bundle / "events.jsonl"
    progress = {
        "type": "system",
        "subtype": "thinking_tokens",
        "estimated_tokens": 120,
        "estimated_tokens_delta": 50,
        "session_id": "00000000-0000-4000-8000-000000000001",
        "uuid": "00000000-0000-4000-8000-000000000002",
    }
    trace = (_init(bundle), progress, _tool("Read", file_path="REQUEST.md"), _result())
    events.write_text(_jsonl(*trace), encoding="utf-8")

    report = host.Telemetry()
    assert claude._scan_events(events, bundle, report) == ANSWER
    assert (report.tokens_in, report.tokens_out) == (61, 9)
    assert claude.main(["--check-events", str(events), "--bundle-root", str(bundle)]) == 0

    for malformed in (
        progress | {"estimated_tokens": True},
        progress | {"estimated_tokens_delta": "50"},
        progress | {"extra": "metadata"},
        progress | {"subtype": "unknown_progress"},
    ):
        events.write_text(_jsonl(_init(bundle), malformed, _result()), encoding="utf-8")
        assert claude.main(["--check-events", str(events), "--bundle-root", str(bundle)]) == 2


@pytest.mark.parametrize(
    ("event", "error"),
    [
        ({"type": "system", "subtype": "compact_boundary"}, "compacted"),
        ({"type": "compact_boundary"}, "compacted"),
        ({"type": "rate_limit_event", "status": {"note": "autoCompact"}}, "compacted"),
        (_tool("Read", file_path="../private.md"), "outside the bundle"),
        (_tool("Write", file_path="../private.md"), "outside the bundle"),
        (_tool("Edit", file_path="../private.md"), "outside the bundle"),
        (_tool("Glob", path="..", pattern="*.md"), "outside the bundle"),
        (_tool("Grep", path="..", pattern="report"), "outside the bundle"),
        (_tool("Grep", pattern="report", glob="../../etc/passwd"), "outside the bundle"),
        (_tool("Glob", pattern="{..,x}/*.md"), "parent path"),
        (_tool("Glob", pattern=".{.}/*"), "outside the bundle"),
        (_tool("Glob", path="sub", pattern="link{,2}/*"), "outside the bundle"),
        (_tool("Glob", path="sub", pattern="l[i]nk/*"), "outside the bundle"),
        (_tool("Read", file_path="FiLe://source.md"), "non-local path"),
        (_tool("Read", file_path=" REQUEST.md"), "non-local path"),
        (_tool("Read", file_path=r"sub\REQUEST.md"), "non-local path"),
        (_tool("Read", file_path="C:REQUEST.md"), "non-local path"),
        (_tool("Read"), "has no path"),
        (_tool("Bash", command="pwd"), "Bash disabled"),
        (_tool("WebFetch"), "outside the allowlist"),
        (_tool("WebSearch"), "outside the allowlist"),
        (_tool("NotebookEdit"), "outside the allowlist"),
        (_tool("mcp__vendor__lookup"), "outside the allowlist"),
        (_tool("Unknown"), "outside the allowlist"),
        (_returned("method [Output truncated for size]"), "truncation"),
        (_returned("Read: PARTIAL view"), "truncation"),
        (_returned(f"Found {OUTSIDE}"), "outside the bundle"),
        (_user(f"Found {OUTSIDE}"), "outside the bundle"),
        (_returned("source", OUTSIDE), "outside the bundle"),
        (_returned("source", {"file": {"content": OUTSIDE}}), "outside the bundle"),
        (_returned("source", {"stdout": OUTSIDE}), "outside the bundle"),
        (_returned("source", {"stderr": OUTSIDE}), "outside the bundle"),
        (_returned("first page", {"file": {"truncatedByTokenCap": True}}), "token-cap truncation"),
        (_returned("source", {"file": {"filePath": "../source.md"}}), "outside the bundle"),
        (_result(is_error=True), "reported an error"),
        (_result(stop_reason="max_tokens"), "truncated at the model limit"),
        (_result(usage={"input_tokens": True, "output_tokens": 9}), "invalid Claude token count"),
        ([], "event must be a JSON object"),
        ({"type": "system", "subtype": "permission_denied"}, "unknown Claude event"),
    ],
)
def test_event_scanner_fails_closed(
    tmp_path: Path, event: object, error: str, capsys: pytest.CaptureFixture[str]
) -> None:
    bundle = tmp_path.resolve()
    events = bundle / "events.jsonl"
    events.write_text(_jsonl(_init(bundle), event, _result()), encoding="utf-8")
    telemetry = host.Telemetry()
    with pytest.raises(ValueError, match=error):
        claude._scan_events(events, bundle, telemetry)
    assert telemetry.compacted is (error == "compacted")
    assert claude.main(["--check-events", str(events), "--bundle-root", str(bundle)]) == 2
    assert error in capsys.readouterr().err
    if "truncation" in error:
        report = host.Telemetry()
        assert claude._scan_events(events, bundle, report, retry=True) == ANSWER
        assert report.truncated_outputs


def _glob_stream(bundle: Path, tool: str, pattern: str) -> Path:
    arguments = {"pattern": pattern} if tool == "Glob" else {"pattern": "report", "glob": pattern}
    events = bundle / "events.jsonl"
    events.write_text(_jsonl(_init(bundle), _tool(tool, **arguments), _result()), encoding="utf-8")
    return events


@pytest.mark.parametrize("tool", ["Glob", "Grep"])
@pytest.mark.parametrize("pattern", ["*.{md,json}", "{a,b}/*.md", "input-{1,2}/*.p0*.md"])
def test_glob_accepts_plain_brace_alternatives(tmp_path: Path, tool: str, pattern: str) -> None:
    bundle = tmp_path.resolve()
    events = _glob_stream(bundle, tool, pattern)
    assert claude._scan_events(events, bundle, host.Telemetry()) == ANSWER


@pytest.mark.parametrize("tool", ["Glob", "Grep"])
@pytest.mark.parametrize(
    "pattern",
    [
        "{..,x}/*.md",
        "{.,x}/*.md",
        "{a/b,c}",
        "{,md}",
        "*.{md,tar.gz}",
        "{a,{b,c}}",
        "{a}",
        "[ab]/*.md",
        "{a,b}/../*.md",
        "../*.md",
    ],
)
def test_glob_refuses_other_braces_brackets_and_parents(
    tmp_path: Path, tool: str, pattern: str
) -> None:
    bundle = tmp_path.resolve()
    events = _glob_stream(bundle, tool, pattern)
    with pytest.raises(host.OutsideBundle, match="outside the bundle"):
        claude._scan_events(events, bundle, host.Telemetry())


@pytest.mark.parametrize("tool", ["Glob", "Grep"])
def test_glob_refuses_a_brace_group_above_the_bundle(tmp_path: Path, tool: str) -> None:
    """A folder above the bundle must not be rewritten into one that exists."""
    bundle = tmp_path.resolve() / "x" / "bundle"
    bundle.mkdir(parents=True)
    events = _glob_stream(bundle, tool, f"{tmp_path.resolve()}/{{x,y}}/bundle/*.md")
    with pytest.raises(host.OutsideBundle, match="outside the bundle"):
        claude._scan_events(events, bundle, host.Telemetry())


@pytest.mark.parametrize("tool", ["Glob", "Grep"])
def test_glob_accepts_plain_braces_beneath_the_bundle(tmp_path: Path, tool: str) -> None:
    bundle = tmp_path.resolve()
    events = _glob_stream(bundle, tool, f"{bundle}/*.{{md,json}}")
    assert claude._scan_events(events, bundle, host.Telemetry()) == ANSWER


def test_module_retry_prompt_asks_for_the_answer_as_the_message() -> None:
    prompt = claude._prompt(True, False).decode()

    assert prompt.startswith(host.PROMPT)
    assert (
        "This is a correction. This host cannot write files or run scripts: return the "
        "complete corrected Markdown as your final message, not `Done.`"
    ) in prompt
    assert ".tmp/answer.md" not in prompt
    assert "Write the" not in prompt
    assert "reply `Done.`" not in prompt


def _second_attempt(run: Path) -> host.Request:
    folder = run / "requests" / "CP-1" / ("a" * 64)
    folder.mkdir(parents=True)
    previous = folder / "1.response.md"
    previous.write_bytes(ANSWER.encode())
    item = host.BundleInput("Previous answer", previous, "1.response.md", _sha(ANSWER.encode()))
    feedback = ["Feedback:", "- Page 2 of deal.pdf: mark the citation as read by OCR."]
    return host.Request("CP-1", 2, folder / "2.response.md", [], feedback, {}, item)


def _message_only_request() -> str:
    digest = _sha(ANSWER.encode())
    return (
        "Answer needed: CP-1, attempt 2\n"
        f"Previous answer: 1.response.md sha256 {digest} at\n"
        '  "input-1/1.response.md"\n'
        "This is your previous answer. Read every page of it, one page at a time. "
        "Correct every fault listed under Feedback. "
        "Keep everything else exactly as it is. "
        "Return the complete corrected answer, not a list of changes, as your final message.\n"
        "Feedback:\n"
        "- Page 2 of deal.pdf: mark the citation as read by OCR.\n"
    )


@pytest.mark.parametrize("message", [ANSWER, "Done."])
def test_claude_driver_second_attempt_asks_for_and_takes_the_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    folder = tmp_path.resolve()
    request = _second_attempt(folder / "run")
    logs = folder / "logs"
    logs.mkdir(mode=0o700)
    seen: list[str] = []

    def spawn(argv: Sequence[str], *, cwd: Path, stdout: BinaryIO, **kwargs: object) -> Mock:
        if list(argv) == ["claude", "auth", "status", "--json"]:
            stdout.write(json.dumps(SUBSCRIPTION).encode())
        else:
            seen.append((cwd / "REQUEST.md").read_text(encoding="utf-8"))
            trace = _jsonl(_init(cwd), _result(result=message))
            stdout.write(trace.encode())
        stdout.flush()
        child = MagicMock(returncode=0)
        child.poll.return_value = 0
        return child

    monkeypatch.setattr(host.subprocess, "Popen", Mock(side_effect=spawn))
    driver = claude.ClaudeDriver(host.CodexRoute(MODEL, "medium", "default", 60), logs, set())

    if message == "Done.":
        with pytest.raises(ValueError, match=re.escape(DONE_REFUSAL)):
            driver.call(request, retry=False)
        assert not request.answer.exists()
    else:
        driver.call(request, retry=False)
        assert request.answer.read_bytes() == ANSWER.encode()
    assert seen == [_message_only_request()]


def test_codex_second_attempt_request_is_unchanged(tmp_path: Path) -> None:
    run = tmp_path.resolve() / "run"
    request = _second_attempt(run)
    bundle = tmp_path.resolve() / "bundle"
    bundle.mkdir()

    host._build_bundle(request, set(), bundle)

    digest = _sha(ANSWER.encode())
    assert (bundle / "REQUEST.md").read_text(encoding="utf-8") == (
        "Answer needed: CP-1, attempt 2\n"
        f"Previous answer: 1.response.md sha256 {digest} at\n"
        '  "input-1/1.response.md"\n'
        "This is your previous answer. Read every page of it, one page at a time. "
        "Correct every fault listed under Feedback by editing a copy with a script. "
        "Keep everything else exactly as it is. "
        "To return the complete corrected answer, not a list of changes, "
        "write it to `.tmp/answer.md` in this bundle and reply `Done.`\n"
        "Feedback:\n"
        "- Page 2 of deal.pdf: mark the citation as read by OCR.\n"
    )


LONG = "Revenue rose 1,003.0 in 2025.\n" * 600  # well past the size Codex cuts command output


def _long_stream(bundle: Path, tool: dict[str, object], returned: dict[str, object]) -> Path:
    events = bundle / "events.jsonl"
    trace = _jsonl(_init(bundle), tool, returned, _result())
    events.write_text(trace, encoding="utf-8")
    return events


@pytest.mark.parametrize(
    "tool", [_tool("Read", file_path="REQUEST.md"), _tool("Grep", pattern="Revenue")]
)
def test_a_complete_long_result_is_not_a_truncated_one(
    tmp_path: Path, tool: dict[str, object]
) -> None:
    assert len(LONG) > host.OUTPUT_BYTES
    bundle = tmp_path.resolve()
    events = _long_stream(bundle, tool, _returned(LONG))
    report = host.Telemetry()
    assert claude._scan_events(events, bundle, report) == ANSWER
    assert report.truncated_outputs == []


@pytest.mark.parametrize(
    "returned",
    [
        _returned(LONG + "[Output truncated for size]"),
        _user([{"type": "tool_result", "content": LONG, "is_truncated": True}]),
        _returned(LONG, {"file": {"truncatedByTokenCap": True}}),
    ],
    ids=["notice", "is_truncated", "token-cap"],
)
def test_a_long_result_with_a_real_truncation_signal_still_raises(
    tmp_path: Path, returned: dict[str, object]
) -> None:
    bundle = tmp_path.resolve()
    events = _long_stream(bundle, _tool("Read", file_path="REQUEST.md"), returned)
    with pytest.raises(host.TruncatedRead, match="Claude tool output truncation"):
        claude._scan_events(events, bundle, host.Telemetry())
    report = host.Telemetry()
    assert claude._scan_events(events, bundle, report, retry=True) == ANSWER
    assert len(report.truncated_outputs) == 1


def test_a_long_result_naming_an_outside_path_still_raises(tmp_path: Path) -> None:
    bundle = tmp_path.resolve()
    returned = _returned(LONG + f"Found {OUTSIDE}\n")
    events = _long_stream(bundle, _tool("Read", file_path="REQUEST.md"), returned)
    with pytest.raises(host.OutsideBundle, match="outside the bundle"):
        claude._scan_events(events, bundle, host.Telemetry())


@pytest.mark.parametrize(
    ("module_retry", "truncated_retry"), [(False, False), (True, False), (False, True)]
)
def test_prompt_explains_supported_bundle_paths(module_retry: bool, truncated_retry: bool) -> None:
    prompt = claude._prompt(module_retry, truncated_retry).decode()

    assert "exact relative paths" in prompt
    assert "braces or brackets" in prompt
    assert "commas" in prompt


def test_host_method_requires_ocr_marker_at_every_citation(sources: Path, launch: Launch) -> None:
    _write_pdf(sources, "deal.pdf")
    method = (launch().directory / "instructions" / "CP-1.md").read_text(encoding="utf-8")

    assert "every citation" in method
    assert "read by OCR" in method


def test_glob_resolves_from_tool_path(tmp_path: Path) -> None:
    bundle = tmp_path.resolve() / "bundle"
    (bundle / "sub").mkdir(parents=True)
    (bundle / "sub" / "link").symlink_to(tmp_path, target_is_directory=True)
    trace = bundle / "events.jsonl"
    trace.write_text(_jsonl(_init(bundle), _tool("Glob", path="sub", pattern="link/*"), _result()))
    with pytest.raises(host.OutsideBundle, match="outside the bundle"):
        claude._scan_events(trace, bundle, host.Telemetry())


@pytest.mark.parametrize("tail", ["", "{\n", _jsonl(_result(), _tool("WebSearch"))])
def test_event_scanner_refuses_incomplete_or_ambiguous_transcript(
    tmp_path: Path, tail: str
) -> None:
    bundle = tmp_path.resolve()
    events = bundle / "events.jsonl"
    events.write_text(_jsonl(_init(bundle)) + tail, encoding="utf-8")
    with pytest.raises(ValueError):
        claude._scan_events(events, bundle, host.Telemetry())


def test_rejects_bad_process_kwargs_and_model_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher, popen = Mock(), Mock()
    monkeypatch.setattr(host, "_run_untracked", launcher)
    monkeypatch.setattr(host.subprocess, "Popen", popen)
    driver = host.Driver(host.CodexRoute(MODEL, "medium", "default", 1), tmp_path, set())
    start = driver._start_process(Event(), host.Telemetry(), [], (Mock(), Mock()), {}, cws=tmp_path)
    with pytest.raises(TypeError, match="unexpected kwargs: .*cws"), start:
        pytest.fail("unexpected kwarg reached the spawn")
    pins = tmp_path / "pinned.txt"
    pins.write_text("", encoding="utf-8")
    command = ["test-host-launcher", "--config", "host", "--out", str(tmp_path / "run")]
    options = ["--pinned", str(pins), "--log-dir", str(tmp_path / "logs"), "--", *command]
    for model in ("--settings=other", "", "two words", "opus\x00"):
        assert claude.main([f"--model={model}", *options]) == 2
    assert not popen.called and not launcher.called


@pytest.mark.parametrize("allowed", [True, False, "wrong model"])
def test_drive_single_host_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, allowed: bool | str
) -> None:
    folder = tmp_path.resolve()
    run, logs, config = folder / "run", folder / "logs", folder / "config"
    config.mkdir()
    block, answer = request_block(run, "CP-1")
    status, printed = waiting_step(readiness(run, ("CP-1",)), block)
    command = ["test-host-launcher", "--config", "host", "--prior", "none", "--out", str(run)]
    pins = folder / "pinned.txt"
    pins.write_text("", encoding="utf-8")
    polluted_keys = (
        "ANTHROPIC_BASE_URL HEADROOM_BACKEND ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN "
        "OPENAI_API_KEY CODEX_API_KEY CLAUDE_CODE_OAUTH_TOKEN"
    )
    polluted = polluted_keys.split()
    for key in polluted:
        monkeypatch.setenv(key, "test-only")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    prompts: list[bytes] = []

    def relaunch(argv: list[str]) -> subprocess.CompletedProcess[str]:
        assert argv == [*command, "--parallel-modules", "2"]
        if answer.exists():
            assert answer.read_text(encoding="utf-8") == ANSWER
            return subprocess.CompletedProcess(argv, 0, "Accepted: CP-1\n", "")
        return subprocess.CompletedProcess(argv, status, printed, "")

    def spawn(
        argv: Sequence[str], *, cwd: Path, env: dict[str, str], stdout: BinaryIO, **kwargs: object
    ) -> Mock:
        assert cwd.name == "bundle" and cwd.is_relative_to(logs)
        assert (cwd / "input-1" / "CP-1.md").read_text(encoding="utf-8") == "# Synthetic method\n"
        assert kwargs["start_new_session"] is True
        assert set(env).isdisjoint(polluted)
        assert env["CLAUDE_CONFIG_DIR"] == str(config)
        assert env["XLOOP_CHILD"] == "1"
        assert {env[key] for key in ("TMPDIR", "TMP", "TEMP")} == {str(cwd / ".tmp")}
        if list(argv) == ["claude", "auth", "status", "--json"]:
            auth = SUBSCRIPTION if allowed else {**SUBSCRIPTION, "authMethod": "api_key"}
            stdout.write(json.dumps(auth).encode())
        else:
            assert allowed
            expected = (
                "claude -p --output-format stream-json --verbose --no-session-persistence "
                f"--model {MODEL} --effort medium --restricted --safe-mode --strict-mcp-config "
                "--disable-slash-commands --no-chrome --permission-mode dontAsk "
                "--permission-prompts none --tools Read,Glob,Grep --add-dir"
            )
            assert list(argv) == [*expected.split(), str(cwd)]
            model = "claude-sonnet-5-6" if allowed == "wrong model" else MODEL
            trace = _jsonl(_init(cwd, model), API_RETRY, _result())
            stdout.write(trace.encode())
        stdout.flush()
        child = MagicMock(returncode=0)
        child.stdin.write.side_effect = prompts.append
        child.poll.return_value = 0
        return child

    launcher, popen = Mock(side_effect=relaunch), Mock(side_effect=spawn)
    monkeypatch.setattr(host, "_run_untracked", launcher)
    monkeypatch.setattr(host.subprocess, "Popen", popen)
    code = claude.main(["--pinned", str(pins), "--log-dir", str(logs), "--", *command])
    _check_run_output(allowed, logs, answer, prompts, (code, launcher.call_count, popen.call_count))


def _check_run_output(
    allowed: bool | str, logs: Path, answer: Path, prompts: list[bytes], stats: tuple[int, int, int]
) -> None:
    code, launches, spawns = stats
    (record,) = map(json.loads, (logs / "driver-log.jsonl").read_text().splitlines())
    if not allowed:
        assert code == 2 and launches == spawns == 1 and not answer.exists()
        assert "first-party subscription login" in record["error"]
    elif allowed == "wrong model":
        assert code == 2 and not answer.exists()
        assert "model differs" in record["error"]
        assert record["observed_model"] == "claude-sonnet-5-6"
    else:
        assert len(prompts) == 2 and b"REQUEST.md" in prompts[1]
        assert code == 0 and launches == spawns == 2 and answer.read_bytes() == ANSWER.encode()
        assert record["exit"] == 0 and record["answer_source"] == "message"
        assert record["observed_model"] == MODEL and record["tokens_out"] == 9
        assert record["reconnects"] == 1 and record["tokens_in"] == 61
        assert not Path(record["bundle_root"]).exists()
        check = ["--check-events", str(logs / record["events_file"])]
        assert claude.main([*check, "--bundle-root", record["bundle_root"]]) == 0
