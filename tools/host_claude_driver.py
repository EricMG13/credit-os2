"""Drive private CP-OS host requests via `python -m tools.host_claude_driver`."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import override

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import host_codex_driver as host

_ENV_KEY_NAMES = (
    "PATH HOME CLAUDE_CONFIG_DIR USER LOGNAME SHELL TMPDIR TMP TEMP "
    "LANG LC_ALL LC_CTYPE TERM SYSTEMROOT APPDATA LOCALAPPDATA"
)
ENV_KEYS = _ENV_KEY_NAMES.split()
CLI_TOOLS = ("Read", "Glob", "Grep")
DEFAULT_MODEL = "claude-opus-5-6"
TRUNCATION_NOTICE = re.compile(
    r"(?im)(?:(?:^|\[)(?:tool )?(?:output|result) (?:was )?truncated\b"
    r"|<persisted-output>|\bpartial view\b)"
)
AUDITED_TOOLS = frozenset((*CLI_TOOLS, "Write", "Edit", "Bash"))
# Plain brace alternatives cannot form a separator or a parent segment, as `*` cannot.
PLAIN_BRACES = re.compile(r"\{[A-Za-z0-9_*-]+(?:,[A-Za-z0-9_*-]+)+\}")


def _model_arg(model: str) -> str:
    if not model or model.startswith("-") or not model.isprintable() or re.search(r"\s", model):
        raise ValueError("invalid Claude model")
    return model


def _claude_argv(model: str, effort: str, bundle: Path) -> list[str]:
    command_text = "claude -p --output-format stream-json --verbose --no-session-persistence"
    command = command_text.split()
    policy = (
        "--restricted --safe-mode --strict-mcp-config --disable-slash-commands --no-chrome "
        "--permission-mode dontAsk --permission-prompts none"
    )
    scope = ["--tools", ",".join(CLI_TOOLS), "--add-dir", str(bundle)]
    return [*command, "--model", _model_arg(model), "--effort", effort, *policy.split(), *scope]


def _claude_env(
    environ: Mapping[str, str], bundle_tmp: Path, config_dir: Path | None
) -> dict[str, str]:
    # Copy only these keys. API keys, bearer tokens and backend/proxy overrides stay out.
    env = {key: environ[key] for key in ENV_KEYS if key in environ}
    if config_dir is not None:
        env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    temp = str(bundle_tmp)
    env.update(TMPDIR=temp, TMP=temp, TEMP=temp, XLOOP_CHILD="1")
    return env


def _object(value: object, label: str) -> dict[str, object]:
    if type(value) is not dict:
        raise ValueError(f"Claude {label} must be a JSON object")
    return value


def _tool_path(value: object, bundle: Path, *, glob_base: Path | None = None) -> Path:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Claude file tool requires a valid path")
    if re.match(r"(?i)^(?:~|//|file://|\s|[a-z]:)", value) or "\\" in value:
        raise host.OutsideBundle(f"Claude file tool named a non-local path: {value}")
    if glob_base is not None:
        # Only the part beneath the bundle: braces above it stay and are refused.
        root = f"{bundle}/"
        if not value.startswith("/"):
            value = PLAIN_BRACES.sub("x", value)
        elif value.startswith(root):
            value = root + PLAIN_BRACES.sub("x", value[len(root) :])
    if glob_base is not None and re.search(r"(?:^|[/,])\.\.(?:$|[/,])|[{}\[\]]", value):
        raise host.OutsideBundle(f"Claude glob parent path outside the bundle: {value}")
    return host._bundle_path((glob_base or bundle) / value, bundle)


def _audit_tool(block: dict[str, object], bundle: Path, result: host.Telemetry) -> None:
    name = block.get("name")
    if not isinstance(name, str) or name not in AUDITED_TOOLS:
        raise host.OutsideBundle(f"Claude tool is outside the allowlist: {name}")
    args = _object(block.get("input"), "tool input")
    if name == "Bash":
        command = args.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("Claude Bash tool has no command")
        host._audit_command(command, "", bundle, bundle, result)
        raise host.OutsideBundle("Claude stream used Bash with Bash disabled")
    if "file_path" in args:
        _tool_path(args["file_path"], bundle)
    elif "path" not in args and name not in {"Glob", "Grep"}:
        raise ValueError(f"Claude {name} tool has no path")
    base = _tool_path(args["path"], bundle) if "path" in args else bundle
    if name == "Glob" or (name == "Grep" and "glob" in args):
        pattern = args.get("pattern" if name == "Glob" else "glob")
        _tool_path(pattern, bundle, glob_base=base)


def _tool_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if type(content) is not list:
        raise ValueError("Claude tool result has invalid content")
    texts = []
    for value in content:
        part = _object(value, "tool result part")
        kind, body = part.get("type"), part.get("text")
        if kind == "text" and isinstance(body, str):
            texts.append(body)
        elif kind in ("image", "document"):
            source = _object(part.get("source"), "tool result media source")
            if source.get("type") != "base64" or not isinstance(source.get("data"), str):
                raise ValueError("Claude tool result media must be embedded")
        else:
            raise ValueError(f"unknown Claude tool result part: {kind}")
    return "\n".join(texts)


class _ReportedTruncation(host.TruncatedOutput):
    @override
    def cover(self, output: bytes) -> None:
        """Provider-side omissions have no bytes to match against a reread."""


def _audit_result(
    output: str, bundle: Path, result: host.Telemetry, *, notice: str = "", watch: bool = False
) -> None:
    for token in host._output_path_pattern(bundle).findall(output):
        if host._outside_output_path(token, bundle):
            raise host.OutsideBundle(f"Claude tool result names a path outside the bundle: {token}")
    if match := TRUNCATION_NOTICE.search(output):
        notice = match[0]
    if notice:
        result.truncated_outputs.append(_ReportedTruncation.from_output(notice.encode()))
    elif watch:
        host._watch_output(output.encode(), result.truncated_outputs)


def _audit_tool_metadata(value: object, bundle: Path, result: host.Telemetry) -> None:
    if isinstance(value, str):
        _audit_result(value, bundle, result)
    if not isinstance(value, dict):
        return
    for record in (value, value.get("file")):
        if not isinstance(record, dict):
            continue
        for key in ("filePath", "outputDir"):
            if key in record:
                _tool_path(record[key], bundle)
        for key in ("content", "stdout", "stderr"):
            if isinstance(body := record.get(key), str):
                _audit_result(body, bundle, result)
        if record.get("truncatedByTokenCap") is True:
            _audit_result("", bundle, result, notice="Read token-cap truncation")
    if isinstance(filenames := value.get("filenames"), list):
        for path in filenames:
            _tool_path(path, bundle)


def _audit_message(
    event: dict[str, object], bundle: Path, result: host.Telemetry, role: str
) -> None:
    message = _object(event.get("message"), "message")
    content = message.get("content")
    if role == "user":
        _audit_tool_metadata(event.get("tool_use_result"), bundle, result)
        if isinstance(content, str):
            _audit_result(content, bundle, result)
            return
    if type(content) is not list:
        raise ValueError(f"Claude {role} message has invalid content")
    for value in content:
        block = _object(value, "message content")
        kind = block.get("type")
        if role == "assistant" and kind == "tool_use":
            _audit_tool(block, bundle, result)
        elif role == "user" and kind == "tool_result":
            notice = "tool marked its result truncated" if block.get("is_truncated") else ""
            output = _tool_text(block.get("content"))
            _audit_result(output, bundle, result, notice=notice, watch=True)
        elif role == "user" and kind == "text" and isinstance(body := block.get("text"), str):
            _audit_result(body, bundle, result)
        elif kind not in ("text", "thinking", "redacted_thinking"):
            raise ValueError(f"unknown Claude {role} content: {kind}")


def _observe_init(
    event: dict[str, object], bundle: Path, result: host.Telemetry, requested_model: str
) -> None:
    model, cwd = event.get("model"), event.get("cwd")
    if not isinstance(model, str) or not model or not isinstance(cwd, str):
        raise ValueError("Claude init must identify the model and working directory")
    if not Path(cwd).is_absolute() or host._bundle_path(Path(cwd), bundle) != bundle:
        raise host.OutsideBundle(f"Claude working directory differs from its bundle: {cwd}")
    if event.get("apiKeySource") not in (None, "none", "oauth"):
        raise ValueError("Claude init reported an API key")
    if event.get("mcp_servers"):
        raise ValueError("Claude init reported MCP servers")
    result.observed.update(model=model, cwd=cwd)
    family = re.fullmatch(r"claude-(opus|sonnet|haiku|fable)(?:-[0-9]+)+", model)
    version = re.sub(r"-[0-9]{8}$", "", model)
    if requested_model and requested_model not in (model, version, family[1] if family else None):
        raise ValueError(f"Claude init model differs from {requested_model}: {model}")
    if isinstance(effort := event.get("effort"), str):
        result.observed["effort"] = effort


def _token_count(usage: dict[str, object], key: str, *, default: int | None = None) -> int:
    count = usage.get(key, default)
    if type(count) is not int or count < 0:
        raise ValueError(f"invalid Claude token count: {key}")
    return count


def _audit_system_event(event: dict[str, object], subtype: str, result: host.Telemetry) -> None:
    if subtype == "api_retry":
        result.reconnects += 1
        return
    if subtype != "thinking_tokens":
        raise ValueError(f"unknown Claude event: system/{subtype}")
    fields = {"type", "subtype", "estimated_tokens", "estimated_tokens_delta", "session_id", "uuid"}
    if event.keys() != fields:
        raise ValueError("Claude thinking_tokens event has unexpected or missing fields")
    _token_count(event, "estimated_tokens")
    _token_count(event, "estimated_tokens_delta")
    for key in ("session_id", "uuid"):
        identifier = event[key]
        if not isinstance(identifier, str) or not identifier:
            raise ValueError(f"invalid Claude thinking_tokens identifier: {key}")


def _final_text(event: dict[str, object], result: host.Telemetry) -> str:
    if event.get("subtype") != "success" or event.get("is_error") is not False:
        raise ValueError(f"Claude result reported an error: {event.get('subtype')}")
    if event.get("stop_reason") in ("max_tokens", "model_context_window_exceeded"):
        raise ValueError("Claude final text was truncated at the model limit")
    usage = _object(event.get("usage"), "result usage")
    cached = _token_count(usage, "cache_read_input_tokens", default=0)
    created = _token_count(usage, "cache_creation_input_tokens", default=0)
    result.tokens_in = _token_count(usage, "input_tokens") + cached + created
    result.tokens_out = _token_count(usage, "output_tokens")
    result.cached_tokens_in = cached
    answer = event.get("result")
    if type(answer) is not str:
        raise ValueError("Claude success result has no final text")
    return answer


def _has_compaction(value: object) -> bool:
    if isinstance(value, str):
        return "compact" in value.casefold()
    if isinstance(value, dict):
        return any(map(_has_compaction, value.values()))
    return isinstance(value, list) and any(map(_has_compaction, value))


def _scan_events(
    events: Path, bundle: Path, result: host.Telemetry, retry: bool = False, model: str = ""
) -> str:
    """Read a complete Claude stream and return the audited terminal text."""
    answer = None
    with events.open(encoding="utf-8") as stream:
        for line in stream:
            event = _object(json.loads(line), "event")
            kind, subtype = event.get("type"), event.get("subtype", "")
            if type(kind) is not str or type(subtype) is not str:
                raise ValueError("Claude event requires string type and subtype")
            if _has_compaction(event if kind == "rate_limit_event" else [kind, subtype]):
                result.compacted = True
                raise ValueError("Claude compacted this call")
            if answer is not None:
                raise ValueError("Claude emitted an event after the final result")
            if kind == "system" and subtype == "init" and not result.observed:
                _observe_init(event, bundle, result, model)
            elif not result.observed:
                raise ValueError("Claude stream must begin with system/init")
            elif kind in ("assistant", "user"):
                _audit_message(event, bundle, result, kind)
            elif kind == "result":
                answer = _final_text(event, result)
            elif kind == "system":
                _audit_system_event(event, subtype, result)
            elif kind != "rate_limit_event":
                raise ValueError(f"unknown Claude event: {kind}/{subtype}")
    if result.exit_code or answer is None:
        reason = (
            f"exited {result.exit_code}; see the private stderr log"
            if result.exit_code
            else "stream has no final result"
        )
        raise ValueError(f"Claude {reason}")
    if result.truncated_outputs and not retry:
        first = result.truncated_outputs[0]
        detail = first.data.decode() if isinstance(first, _ReportedTruncation) else "missing bytes"
        raise host.TruncatedRead(f"Claude tool output truncation: {detail}")
    return answer


def _prompt(module_retry: bool, truncated_retry: bool) -> bytes:
    prompt = host.PROMPT
    if module_retry:
        prompt += (
            "\nThis is a correction. This host cannot write files or run scripts: return the "
            "complete corrected Markdown as your final message, not `Done.`"
        )
    prompt += (
        "\nRead the exact relative paths listed in REQUEST.md. Prefer direct reads. "
        "Avoid braces or brackets, commas and parent-directory segments in glob patterns."
    )
    if truncated_retry:
        prompt += "\nUse smaller, consecutive reads so every tool result fits in the output limit."
    return prompt.encode("utf-8")


def _answer_bytes(text: str, module_retry: bool) -> tuple[bytes, str]:
    data, source = text.encode("utf-8"), "message"
    if module_retry and text.strip().casefold() in {"done", "done."}:
        raise ValueError(
            "Claude retry acknowledged the correction "
            "without returning the complete Markdown answer"
        )
    if not data.decode("utf-8").strip():
        raise ValueError("Claude returned an empty answer")
    return data, source


@dataclass
class ClaudeDriver(host.Driver):
    config_dir: Path | None = None
    width: int = 2

    @override
    def answer_batch(self, requests: Sequence[host.Request], limit: int, batch: int) -> bool:
        if len(requests) > self.width:
            raise ValueError(f"launcher requests exceed Claude host width {self.width}")
        return super().answer_batch(requests, limit, batch)

    @override
    def call(
        self, request: host.Request, *, retry: bool, batch: int = 1, started: Event | None = None
    ) -> None:
        name = f"{request.module}-{request.attempt}" + (".retry" if retry else "")
        result = host.Telemetry()
        record: dict[str, object] = {
            "module": request.module,
            "attempt": request.attempt,
            "batch": batch,
            "retry": retry,
            "writer": self.writer,
            "requested_model": self.route.model,
            "requested_effort": self.route.effort,
        }
        if request.previous_answer is not None:
            record["previous_answer_sha256"] = request.previous_answer.digest
        start = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="host-", dir=self.logs) as temp:
                bundle = Path(temp) / "bundle"
                bundle.mkdir()
                record["bundle_root"] = str(bundle)
                host._clear_answer_partials(request.answer.parent)
                host._build_bundle(
                    request, self.pinned, bundle, self.sources_folder, message_only=True
                )
                if started is None and not self._reserve(1)[0]:
                    raise ValueError("maximum Claude host calls reached")
                events = self.logs / f"{name}.events.jsonl"
                prompt = _prompt(request.attempt > 1, retry)
                saved = self._claude_call(bundle, events, result, started or Event(), prompt)
                answer = _scan_events(saved, bundle, result, retry=retry, model=self.route.model)
                data, result.answer_source = _answer_bytes(answer, request.attempt > 1)
            with self._lock:
                self._check_interrupted()
                host._save_answer(request.answer, data)
        except Exception as error:
            record["error"] = host._call_error(error)
            raise
        finally:
            interval = result.process_interval
            same = (
                "tokens_in tokens_out cached_tokens_in compacted reconnects outside_path_suspects "
                "unaudited_commands events_file answer_source"
            )
            record.update(
                {k: getattr(result, k) for k in same.split()},
                truncated_outputs=len(result.truncated_outputs),
                truncated_unresolved=bool(result.truncated_outputs),
                exit=result.exit_code,
                wall_seconds=time.monotonic() - start,
                started_at_seconds=None if interval is None else interval[0] - self.started,
                ended_at_seconds=None if interval is None else interval[1] - self.started,
                **{f"observed_{k}": result.observed.get(k) for k in ("model", "effort", "cwd")},
            )
            with self._lock:
                host._log_record(self.logs / "driver-log.jsonl", record)

    def _claude_call(
        self, bundle: Path, events: Path, result: host.Telemetry, started: Event, prompt: bytes
    ) -> Path:
        bundle_tmp = bundle / ".tmp"
        bundle_tmp.mkdir()
        env = _claude_env(os.environ, bundle_tmp, self.config_dir)
        argv = _claude_argv(self.route.model, self.route.effort, bundle)
        self._check_auth(bundle, env, started)
        with (
            host._call_logs(events, result) as (saved, stream, stderr),
            self._start_process(started, result, argv, (stream, stderr), env, cwd=bundle) as send,
        ):
            result.events_file = saved.name
            result.exit_code = send(prompt)
        return saved

    def _check_auth(self, bundle: Path, env: dict[str, str], started: Event) -> None:
        # Auth status reports account identifiers. Keep its output out of retained logs.
        with (
            tempfile.TemporaryFile(dir=bundle / ".tmp") as output,
            tempfile.TemporaryFile(dir=bundle / ".tmp") as stderr,
            self._start_process(
                started,
                host.Telemetry(),
                ["claude", "auth", "status", "--json"],
                (output, stderr),
                env,
                cwd=bundle,
            ) as send,
        ):
            if send(b"") != 0:
                raise ValueError("Claude subscription auth status failed; check the selected login")
            output.seek(0)
            account = _object(json.load(output), "auth status")
        if (
            account.get("loggedIn") is not True
            or account.get("authMethod") != "claude.ai"
            or account.get("apiProvider") != "firstParty"
            or not isinstance(account.get("subscriptionType"), str)
            or not account.get("subscriptionType")
            or account.get("apiKeySource") not in (None, "none", "oauth")
        ):
            raise ValueError("Claude requires a first-party subscription login")


def _drive(args: argparse.Namespace) -> int:
    command = args.launcher[1:]
    if args.launcher[:1] != ["--"] or not command:
        raise ValueError("give the CP-OS launcher command after --")
    options = host._launcher_options(command)
    if not options.out:
        raise ValueError("Claude host mode requires an explicit launcher --out")
    run = Path(options.out).expanduser().resolve()
    logs = args.log_dir.expanduser().resolve()
    repo = Path(__file__).resolve().parents[1]
    if run.is_relative_to(repo) or logs.is_relative_to(repo):
        raise ValueError("Claude host run and logs must be outside the repository")
    host._separate_logs(logs, run)
    pinned = host._pinned_paths(args.pinned)
    command.extend(["--parallel-modules", str(args.width)])
    if args.dry_run:
        print(f"Claude host: {args.model}, {args.effort} effort, width {args.width}, out {run}")
        return 0
    logs.mkdir(mode=0o700, parents=True, exist_ok=True)
    if logs.stat().st_mode & 0o077:
        raise ValueError("--log-dir must be private to its owner")
    if args.restore_all_registers:
        command.extend(["--register-scope", str(host._restore_scope(run))])
    driver = ClaudeDriver(
        host.CodexRoute(args.model, args.effort, "default", args.timeout),
        logs,
        pinned,
        writer=args.writer,
        sources_folder=options.sources.expanduser().resolve() if options.sources else None,
        config_dir=args.claude_config_dir,
        width=args.width,
    )
    with host._driver_signals(driver):
        return host._launch_batches(driver, command, run, args.max_calls)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--run", action="store_true", help="drive CP-OS (default)")
    modes.add_argument("--dry-run", action="store_true", help="validate options without launching")
    modes.add_argument("--check-events", type=Path)
    parser.add_argument("--bundle-root", type=Path)
    parser.add_argument("--pinned", type=Path)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--effort", choices=("medium", "high"), default="medium")
    parser.add_argument("--claude-config-dir", type=Path)
    parser.add_argument("--writer")
    parser.add_argument("--width", type=int, choices=range(1, host.MAX_BLOCKS + 1), default=2)
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--timeout", "--call-timeout", type=float, default=45 * 60)
    parser.add_argument("--restore-all-registers", action="store_true")
    parser.add_argument("launcher", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.check_events:
            if args.bundle_root is None or args.launcher:
                parser.error("--check-events requires --bundle-root and no launcher command")
            _scan_events(args.check_events, args.bundle_root.resolve(), host.Telemetry())
            return 0
        if args.pinned is None or args.log_dir is None:
            parser.error("--pinned and --log-dir are required in run mode")
        _model_arg(args.model)
        if args.max_calls is not None and args.max_calls < 1:
            parser.error("--max-calls must be positive")
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            parser.error("--timeout must be finite and positive")
        if args.claude_config_dir is not None:
            args.claude_config_dir = args.claude_config_dir.expanduser().resolve()
        return _drive(args)
    except KeyboardInterrupt:
        print("host Claude driver: interrupted", file=sys.stderr)
        return 130
    except (OSError, TypeError, ValueError, RuntimeError) as error:
        print(f"host Claude driver: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
