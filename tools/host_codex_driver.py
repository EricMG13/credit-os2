"""Drive CP-OS host requests with subscription Codex sessions and retain their evidence."""

from __future__ import annotations

import argparse
import ast
import fcntl
import hashlib
import json
import math
import os
import posixpath
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager, ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import partial
from itertools import count
from pathlib import Path
from threading import Event, Lock, current_thread, main_thread
from types import FrameType
from typing import Any, BinaryIO, overload

from deploy_vii import registry
from deploy_workflow.credit_os_chips import _pdf_text_pin, _source_path_parts
from deploy_workflow.handoff_contract import request_fingerprint
from deploy_workflow.library_index import (
    _COMPLETED,
    json_object,
    read_inside,
    read_pinned,
    report_completion,
)

PAGE_INDEX_NAME = "PAGE_INDEX.json"
PAGE_BYTES = 8192
OUTPUT_BYTES = 9728
VISIBLE_BYTES = 4096
MIN_COVER = 32
MAX_CANDIDATES = 1000
MAX_BLOCKS = 4
WAIT_POLL_SECONDS = 0.05
MODULE = re.compile(r"CP-[A-Z0-9]+")
HEADER = re.compile(rf"Answer needed: ({MODULE.pattern}), attempt ([1-9]\d*)/([1-9]\d*)")
REQUEST_CLOSING = (
    "Write the answer as UTF-8 Markdown at the Answer path, then run the same command."
)
ANSWER_PARTIAL = ".{attempt}.answer.partial"
ANSWER_PARTIAL_PATTERN = re.compile(
    re.escape(ANSWER_PARTIAL).replace(re.escape("{attempt}"), r"[1-9][0-9]*")
)
NAMED_FILE = re.compile(r"(.+?) sha256 ([0-9a-f]{64}) at (.+)")
HANDOFF_PATH = re.compile(
    rf"requests/({MODULE.pattern})/[0-9a-f]{{64}}/([1-9][0-9]*)\.response\.md"
)
CP8_REFUSAL = "the host Codex driver does not run CP-8 (D780); start a new run with --prior none"
NEWS_PACK_FILENAME = "_news_pack.json"
NEWS_PACK_SEALED_NAME = "news_pack_sealed.json"
NEWS_PACK_VIEW_NAME = "news_pack_view.json"
CONVERTED_SUFFIXES = {".htm", ".html", ".docx", ".pptx"}
SHELL_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
OPAQUE_GROUP_OPENERS = {"opaque_open", "short_loop_open"}
# Recognize operators before shlex removes quoting. A quoted "|" remains an operand.
SHELL_LEXEME = re.compile(
    r"""(?P<space>[ \t\r]+)|(?P<opaque_open>[<>=]\(|\((?=[ \t]*\)))|"""
    rf"""(?P<short_loop_open>(?:for|foreach)(?:[ \t]+{SHELL_NAME})+[ \t]*\()|"""
    r"""(?P<redirect>(?:\d+|&)?(?:<<<|<<-?|<>&?|<&|<|>>[!|]?|>[!|&]?))|"""
    r"""(?P<separator>\|[|&]?|&&?|[;\n()])|"""
    r"""(?P<word>(?:[^\s'"\\();<>|&]+|'[^']*'|"(?:[^"\\]|\\[\s\S])*"|\\[\s\S])+)"""
)
SHELL_QUOTED_OR_ESCAPED = re.compile(r"""'[^']*'|"(?:[^"\\]|\\[\s\S])*"|\\[\s\S]""")
UNQUOTED_TILDE = re.compile(
    rf"""{SHELL_QUOTED_OR_ESCAPED.pattern}|(?:^|(?<=[\s;|&(=<>:]))(?P<path>~[^\s'";&|()<>]*)"""
)
SHELL_DOUBLE_ESCAPE = re.compile(r"\\[\s\S]")
SHELLS = {"bash", "sh", "zsh"}
SHELL_SCRIPT_FLAG = re.compile(r"-[A-Za-z]*c[A-Za-z]*")
RESERVED_WORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "fi", "time"}
PRECOMMAND_MODIFIERS = {"builtin", "command", "noglob", "nocorrect", "nohup", "-"}
UNVERIFIABLE_COMMANDS = {
    "chdir",
    "pushd",
    "popd",
    "eval",
    "exec",
    "source",
    ".",
    "emulate",
    "fc",
    "r",
    "alias",
    "unalias",
    "function",
    "autoload",
    "trap",
    "setopt",
    "unsetopt",
    "hash",
    "enable",
    "disable",
    "zmodload",
    "read",
    "vared",
    "getopts",
    "mapfile",
    "readarray",
    "case",
    "select",
    "coproc",
    "repeat",
    "foreach",
    "xargs",
    "env",
    "sudo",
    "doas",
}
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
SAFE_SET = re.compile(r"[-+][euxv]+|[-+][euxv]*o")
LOOP_VARIABLE = re.compile(rf'(?P<quote>"?)\$(?:({SHELL_NAME})|\{{({SHELL_NAME})\}})(?P=quote)')
MACHINE_ROOTS = {
    "applications",
    "library",
    "system",
    "users",
    "volumes",
    "bin",
    "cores",
    "dev",
    "etc",
    "home",
    "opt",
    "private",
    "sbin",
    "tmp",
    "usr",
    "var",
}
OUTPUT_ROOTS = {"users", "volumes", "private", "tmp", "var"}
PATH_BOUNDARY = r"""(?:^|(?<=[\s=:,;'"(<>\[{|]))"""
PATH_CHARS = r"""[^\s'"<>()\[\]{}|;,\x60:]"""
UNSPACED_PATH = rf"/(?!/){PATH_CHARS}+"
PATH_TOKEN = re.compile(rf"{PATH_BOUNDARY}({UNSPACED_PATH})")
GLUED_OPTION = re.compile(r"^-[A-Za-z]+(?=/)")
PARENT_COMPONENT = re.compile(r"(?:^|/)\.\.(?:/|$)")
RAW_SEPARATOR = r"""[\s=:,;'"<>()\[\]{}|&\x60]"""
RAW_BOUNDARY = rf"(?:^|(?<={RAW_SEPARATOR}))"
RAW_PATH_CHAR = r"""[^\s=:,;'"<>(){}|&\x60]"""
RAW_PATH_START = rf"{RAW_BOUNDARY}(?:-[A-Za-z]+)?"
RAW_ABSOLUTE = re.compile(rf"{RAW_PATH_START}(/(?:{RAW_PATH_CHAR})*)")
RAW_PARENT = re.compile(rf"(?:{RAW_PATH_START}|(?<=/))\.\.(?=/|$|{RAW_SEPARATOR})")
RAW_CD = re.compile(rf"{RAW_BOUNDARY}cd(?=$|{RAW_SEPARATOR})")
GLOB_CHAR = re.compile(r"[*?\[]")
LITERAL_GLOBS = str.maketrans("*?[]", "____")
DENIAL_SUFFIX = re.compile(
    r"(?:[\w./-]+: )?(.+?): (?:open: )?Operation not permitted(?: \(os error 1\))?",
    re.IGNORECASE,
)
QUOTED_DENIAL = re.compile(r"[^'\n]*'(/[^'\n]+)'")
DENIAL_PREFIX = re.compile(r"(?:zsh(?::\d+)?: )?operation not permitted: (.+)", re.IGNORECASE)
DENIAL_LINE = re.compile(
    r"(?:^|[:\]]\s+)(?:operation not permitted|permission denied)"
    r"(?:\s+\(os error \d+\))?(?:$|[:,]\s+)",
    re.IGNORECASE,
)
PYTHON_TEMP_WARNING = re.compile(
    r"python(?:3(?:\.[0-9]+)?)?: warning: confstr\(\) failed with code [0-9]+: "
    r"couldn't get path of DARWIN_USER_TEMP_DIR; using /tmp instead"
)
PYTHON_CACHE_ERROR = re.compile(
    r"python(?:3(?:\.[0-9]+)?)?: error: couldn't create cache file "
    r"'/tmp/xcrun_db-[A-Za-z0-9]{8}' \(errno=Operation not permitted\)"
)
ZSH_HEREDOC_TEMP_ERROR = re.compile(
    r"zsh:[0-9]+: can't create temp file for here document: operation not permitted"
)
ZSH_NICE_ERROR = re.compile(r"zsh:[0-9]+: nice\(5\) failed: operation not permitted")
FD_ACCESS_ERROR = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._+-]*: /dev/fd/[0-9]+: Operation not permitted"
)
STDIN_ACCESS_ERROR = re.compile(r"([A-Za-z0-9][A-Za-z0-9._+-]*): -: Operation not permitted")
# Tools that read standard input when given `-`; other tools treat it as a name.
STDIN_DASH_TOOLS = frozenset({"cat", "cmp", "comm", "cut", "diff", "grep", "paste", "sort"})
STANDALONE_DASH = re.compile(r"(?<![\w./=-])-(?![\w./=-])")
NON_READ_DIAGNOSTICS = (
    PYTHON_TEMP_WARNING,
    PYTHON_CACHE_ERROR,
    ZSH_HEREDOC_TEMP_ERROR,
    ZSH_NICE_ERROR,
)
SYSTEM_FILES = {Path("/dev") / name for name in ("null", "stdin", "stdout", "stderr")}
SYSTEM_DIRS = tuple(map(Path, ("/bin", "/usr/bin", "/usr/lib", "/System/Library")))
TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")
TOOL_PATH = rf"(?:{'|'.join(TOOL_DIRS)})/[A-Za-z0-9][A-Za-z0-9._+-]*"
TOOL_EXECUTABLE = re.compile(TOOL_PATH)
RAW_TOOL_WORD = re.compile(rf"{TOOL_PATH}(?=[ \t\n;|&)]|$)")
PYTHON_INTERPRETER = re.compile(r"(?:/usr/bin/)?python(?:3(?:\.[0-9]+)?)?")
SUBPROCESS_CALLS = {"run", "call", "check_call", "check_output", "Popen"}
SUBPROCESS_KEYWORDS = {"capture_output", "input", "text", "check"}
CONFIG_WARNING = re.compile(
    r"ignored|falling back|cannot both be set|failed to load", re.IGNORECASE
)
DISABLED_FEATURES = (
    "apps",
    "plugins",
    "remote_plugin",
    "hooks",
    "browser_use",
    "browser_use_external",
    "computer_use",
    "multi_agent",
    "image_generation",
    "view_image",
    "goals",
    "in_app_browser",
    "in_app_local_automation",
    "tool_suggest",
    "skill_mcp_dependency_install",
    "workspace_dependencies",
)
SCOPE_FILE = "docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md"
KNOWN_EVENTS = {
    "thread.started",
    "turn.started",
    "item.started",
    "item.completed",
    "turn.completed",
}
RECONNECT_NOTICE = re.compile(r"^Reconnecting\.\.\. \d+/\d+")
KNOWN_ITEMS = {"agent_message", "command_execution", "error", "reasoning"}
TIERS = {"ultrafast": "ultrafast", "fast": "priority"}
CODEX_ENV = (
    "PATH",
    "HOME",
    "CODEX_HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "TMPDIR",
    "TMP",
    "TEMP",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TERM",
    "SYSTEMROOT",
    "APPDATA",
    "LOCALAPPDATA",
)
PROMPT_READING = (
    "Open REQUEST.md in this bundle. Follow its method and use only the named evidence and "
    "handoffs. Read source pages individually and keep each command output under 9.5 KiB. "
)
PROMPT = PROMPT_READING + "Return only the requested UTF-8 Markdown answer as your final message."
RETRY_ANSWER = ".tmp/answer.md"
RETRY_PROMPT = (
    PROMPT_READING
    + f"Write the complete corrected UTF-8 Markdown answer to `{RETRY_ANSWER}` and reply `Done.`."
)


@dataclass(frozen=True)
class BundleInput:
    label: str
    path: Path
    name: str = ""
    digest: str = ""


@dataclass(frozen=True)
class Request:
    module: str
    attempt: int
    answer: Path
    inputs: list[BundleInput]
    feedback: list[str]
    record: dict[str, object]
    previous_answer: BundleInput | None = None


@dataclass
class Telemetry:
    tokens_in: int | None = None
    tokens_out: int | None = None
    cached_tokens_in: int | None = None
    compacted: bool = False
    reconnects: int = 0
    observed: dict[str, str] = field(default_factory=dict)
    exit_code: int | None = None
    truncated_outputs: list[TruncatedOutput] = field(default_factory=list)
    blocked_read: list[str] = field(default_factory=list)
    unaudited_commands: list[str] = field(default_factory=list)
    outside_path_suspects: list[str] = field(default_factory=list)
    events_file: str | None = None
    answer_source: str | None = None
    process_interval: tuple[float, float] | None = None


@dataclass(frozen=True)
class CodexRoute:
    model: str
    effort: str
    tier: str
    timeout: float


@dataclass(frozen=True)
class CallOptions:
    allow_truncated: bool = False
    module_retry: bool = False
    log_dir: Path | None = None
    start_process: (
        Callable[
            [list[str], tuple[BinaryIO, BinaryIO], dict[str, str]],
            AbstractContextManager[Callable[[bytes], int]],
        ]
        | None
    ) = None


DEFAULT_CALL_OPTIONS = CallOptions()


class TruncatedRead(ValueError):
    """A command's omitted output bytes were absent from later bounded reads."""


class OutsideBundle(ValueError):
    """An event names a path that cannot be verified inside the bundle."""

    def __init__(self, message: str, *, path: str | None = None) -> None:
        super().__init__(message)
        self.path = path


class UnverifiableCommand(OutsideBundle):
    """The shell audit could not interpret a command construct."""


def _absolute(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError(f"expected an absolute pinned or request path: {path}")
    return path


def _pinned_paths(path: Path) -> set[Path]:
    pins = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        candidate = _absolute(line)
        if candidate.is_symlink() or candidate.resolve() != candidate:
            raise ValueError(f"pinned path must be resolved and cannot use symlinks: {candidate}")
        # Known output paths may be listed before the launcher creates them.
        if candidate.exists():
            if not candidate.is_file():
                raise ValueError(f"pinned path is not a regular file: {candidate}")
            pins.add(candidate)
    return pins


def _one(lines: Sequence[str], label: str) -> str:
    values = [line[len(label) :].strip() for line in lines if line.startswith(label)]
    if len(values) != 1:
        raise ValueError(f"expected exactly one launcher {label} line")
    return values[0]


def _request_input(line: str) -> BundleInput | None:
    label, _, value = line.partition(":")
    if label == "Method":
        return BundleInput(label, _absolute(value.strip()))
    if label in {"Source", "Handoff"}:
        match = NAMED_FILE.fullmatch(value.strip())
        if match is None:
            raise ValueError(f"invalid {label} line: {line}")
        name, digest, path = match.groups()
        return BundleInput(label, _absolute(path), name, digest)
    return None


def _feedback_text(line: str) -> str:
    """A Feedback: line's text; the launcher writes a tab as the escaped text ``\\t``."""
    return line.removeprefix("Feedback:").replace("\\t", "").strip()


def _read_regular(path: Path, label: str, *, single_link: bool = False) -> bytes:
    try:
        if path.parent.resolve() != path.parent or stat.S_ISLNK(mode := path.lstat().st_mode):
            raise ValueError(f"{label} path must be resolved and cannot use symlinks: {path}")
        if not stat.S_ISREG(mode):
            raise ValueError(f"{label} is not a regular file: {path}")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError as error:
        raise FileNotFoundError(f"{label} is missing: {path}") from error
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{label} is not a regular file: {path}")
        if single_link and info.st_nlink != 1:
            raise ValueError(f"{label} cannot use hard links: {path}")
        return stream.read()


def _read_record(
    path: Path, label: str = "Launcher record", *, single_link: bool = False
) -> dict[str, object]:
    record = json.loads(_read_regular(path, label, single_link=single_link))
    if not isinstance(record, dict):
        raise TypeError(f"{label} must be a JSON object: {path}")
    return record


def _previous_answer(answer: Path, attempt: int) -> BundleInput | None:
    if attempt == 1:
        return None
    if re.fullmatch(r"[0-9a-f]{64}", answer.parent.name) is None:
        raise ValueError(f"Previous answer requires a request fingerprint: {answer.parent}")
    prior = answer.with_name(f"{attempt - 1}.response.md")
    review_path = answer.with_name(f"{attempt - 1}.review.json")
    review = _read_record(review_path, "Previous answer review", single_link=True)
    digest = review.get("response_sha256")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise ValueError(f"Previous answer review has no valid response_sha256: {review_path}")
    return BundleInput("Previous answer", prior, prior.name, digest)


def _request(output: str, directory: Path) -> Request:
    lines = output.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("Answer needed:")]
    if len(starts) != 1 or (header := HEADER.fullmatch(lines[starts[0]])) is None:
        raise ValueError("expected one valid Answer needed: block")
    module, attempt, maximum = header.groups()
    if module == "CP-8":
        raise ValueError(CP8_REFUSAL)
    block = lines[starts[0] + 1 :]
    answer = _absolute(_one(block, "Answer:"))
    request = _absolute(_one(block, "Request:"))
    response_parts = answer.relative_to(directory).parts
    if (
        len(response_parts) != 4
        or response_parts[:2] != ("requests", module)
        or int(attempt) > int(maximum)
        or answer.name != f"{attempt}.response.md"
        or request != answer.with_name(f"{attempt}.request.json")
        or answer.resolve() != answer
    ):
        raise ValueError(f"invalid launcher Answer: path {answer}")
    record = _read_record(request)
    number = record.get("attempt")
    if record.get("module_id") != module or type(number) is not int or number != int(attempt):
        raise ValueError(f"launcher request module or attempt mismatch: {request}")
    _one(block, "Method:")
    inputs = [item for line in block if (item := _request_input(line)) is not None]
    feedback = [line for line in block if line.startswith("Feedback:")]
    if number > 1 and not any(_feedback_text(line) for line in feedback):
        raise ValueError(f"Retry requires a launcher Feedback: line: {request}")
    return Request(
        module, number, answer, inputs, feedback, record, _previous_answer(answer, number)
    )


def _requests(lines: list[str], directory: Path) -> list[Request]:
    starts = [index for index, line in enumerate(lines) if line.startswith("Answer needed:")]
    if not 1 <= len(starts) <= MAX_BLOCKS:
        raise ValueError(f"expected 1 to {MAX_BLOCKS} Answer needed: blocks, got {len(starts)}")
    readiness = lines[: starts[0]]
    for label in ("Modules:", "Manifest:"):
        if not any(line.startswith(label) for line in readiness):
            raise ValueError(f"expected launcher {label} line before the first request block")

    requests = []
    for start, stop in zip(starts, [*starts[1:], len(lines)], strict=True):
        try:
            end = lines.index(REQUEST_CLOSING, start + 1, stop)
        except ValueError:
            raise ValueError(f"missing request closing line for {lines[start]}") from None
        if stop < len(lines) and any(line.strip() for line in lines[end + 1 : stop]):
            raise ValueError(
                f"unexpected launcher output between request blocks after {lines[start]}"
            )
        requests.append(_request("\n".join(lines[start:end]), directory))

    if len({request.module for request in requests}) != len(requests):
        raise ValueError("duplicate module in launcher request blocks")
    if len({request.answer for request in requests}) != len(requests):
        raise ValueError("duplicate Answer: path in launcher request blocks")
    return requests


def _pages(data: bytes, _path: Path, limit: int = PAGE_BYTES) -> Iterator[bytes]:
    page = bytearray()
    for line in data.splitlines(keepends=True):
        if len(page) + len(line) > limit:
            if page:
                yield bytes(page)
            page.clear()
        start = 0
        while len(line) - start > limit:
            end = start + limit
            while end > start and (line[end] & 0xC0 == 0x80 or line[end - 1 : end + 1] == b"\r\n"):
                end -= 1
            if end == start:
                raise ValueError(f"cannot split source at a UTF-8 boundary: {_path}")
            yield line[start:end]
            start = end
        page.extend(line[start:])
    if page:
        yield bytes(page)


def _request_pin_agrees(item: BundleInput, request: Request, text_sha: str) -> bool:
    record = request.record
    if "module_id" not in record and "source_text_pins" not in record:
        return True  # A minimal bundle request has no fingerprinted inputs.
    if "module_id" in record:
        inputs = {k: v for k, v in record.items() if k not in {"attempt", "feedback"}}
        digest = request_fingerprint(inputs)
        if digest != request.answer.parent.name or not _listed_input(request, "sources", item):
            return False
    pins = record.get("source_text_pins")
    return isinstance(pins, dict) and pins.get(item.name) == text_sha


def _identity_pin_agrees(run: Path, name: str, relative: str, text_sha: str) -> bool:
    identity = "identity.json"
    if not os.path.lexists(run / identity):
        return True
    pins = json_object(read_inside(run, identity), identity).get("source_text_pins")
    return isinstance(pins, dict) and pins.get(name) == {"path": relative, "sha256": text_sha}


def _verified_pdf_extract(item: BundleInput, run: Path, request: Request) -> bytes | None:
    relative = f"source-text/{item.name}"
    if not _source_path_parts(item.name):
        return None
    try:
        workflow = read_inside(run, "workflow.json")
        if any(_COMPLETED.match(entry) for entry in os.listdir(run)):
            digest = hashlib.sha256(workflow).hexdigest()
            if report_completion(run).get("workflow_sha256") != digest:
                return None
        pin = _pdf_text_pin(json.loads(workflow), item.name)
        if (
            pin is None
            or pin[0] != item.digest
            or not _request_pin_agrees(item, request, pin[1])
            or not _identity_pin_agrees(run, item.name, relative, pin[1])
        ):
            return None
        extract = read_pinned(run, relative, pin[1])
        extract.decode("utf-8")
        return extract
    except (OSError, ValueError, TypeError, RecursionError):
        return None  # Optional derived text is unusable; bundle the admitted PDF itself.


def make_bundle_directory(path: Path) -> None:
    try:
        path.mkdir()
    except FileExistsError as error:
        raise ValueError(f"bundle filename collision: {path}") from error


def _write_new(path: Path, data: bytes, reserved: set[Path] | None = None) -> None:
    if reserved is not None and path in reserved:
        raise ValueError(f"bundle filename collision: {path}")
    try:
        with path.open("xb") as stream:
            stream.write(data)
    except FileExistsError as error:
        raise ValueError(f"bundle filename collision: {path}") from error


def _pageable(data: bytes) -> bool:
    if len(data) <= PAGE_BYTES or data.startswith(b"%PDF") or b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _page_metadata(root: Path, local: Path, data: bytes, reserved: set[Path]) -> dict[str, Any]:
    # A near-limit request may need paging to make room for the index pointer.
    chunks = list(_pages(data, local, min(PAGE_BYTES, len(data) - 1)))
    width = max(2, len(str(len(chunks))))
    pages = []
    offset = 0
    line = 1
    continuation = False
    for number, chunk in enumerate(chunks, 1):
        target = local.with_name(f"{local.stem}.p{number:0{width}d}{local.suffix}")
        _write_new(target, chunk, reserved)
        breaks = len(re.findall(rb"\r\n|\r|\n", chunk))
        ended = chunk.endswith((b"\n", b"\r"))
        pages.append(
            {
                "path": target.relative_to(root).as_posix(),
                "page": number,
                "bytes": len(chunk),
                "byte_start": offset,
                "byte_end": offset + len(chunk),
                "continuation": continuation,
                "line_start": line,
                "line_end": line + breaks - int(ended),
            }
        )
        line += breaks
        offset += len(chunk)
        continuation = not ended
    return {
        "logical_path": local.relative_to(root).as_posix(),
        "page_count": len(pages),
        "total_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "pages": pages,
    }


def _compact_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def _write_index(root: Path, files: list[dict[str, Any]], reserved: set[Path]) -> None:
    files.sort(key=lambda entry: entry["logical_path"])
    manifest = {
        "version": 1,
        "page_bytes": PAGE_BYTES,
        "output_bytes": OUTPUT_BYTES,
        "files": files,
    }
    data = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
    if len(data) > PAGE_BYTES:
        data = _compact_json(manifest)
    if len(data) > PAGE_BYTES:
        # For large manifests, concatenate the numbered parts before parsing.
        parts = list(_pages(data, root / PAGE_INDEX_NAME))
        for number, chunk in enumerate(parts, 1):
            _write_new(root / f"PAGE_INDEX.p{number:06}.json", chunk, reserved)
        manifest.update(files=[], parts=len(parts), pattern="PAGE_INDEX.pNNNNNN.json")
        data = _compact_json(manifest)
    _write_new(root / PAGE_INDEX_NAME, data, reserved)


@dataclass
class PageIndex:
    root: Path
    files: list[dict[str, Any]] = field(default_factory=list)
    reserved: set[Path] = field(default_factory=set)

    def write(self, local: Path, data: bytes) -> list[tuple[Path, bool]]:
        if local.exists():
            raise ValueError(f"bundle filename collision: {local}")
        self.reserved.add(local)
        if not _pageable(data):
            _write_new(local, data)
            return [(local, False)]
        entry = _page_metadata(self.root, local, data, self.reserved)
        self.files.append(entry)
        return [(self.root / page["path"], page["continuation"]) for page in entry["pages"]]

    def finish(self, prompt: str) -> None:
        local = self.root / "REQUEST.md"
        data = prompt.encode()
        pointer = b"\nSee PAGE_INDEX.json. Read each indexed page individually in order.\n"
        if self.files and len(data) + len(pointer) <= PAGE_BYTES:
            data += pointer
        elif self.files and len(data) + len(b"\nPAGE_INDEX.json") <= PAGE_BYTES:
            data += b"\nPAGE_INDEX.json"
        elif self.files or len(data) > PAGE_BYTES:
            entry = _page_metadata(self.root, local, data, self.reserved)
            self.files.append(entry)
            data = (
                f"Read REQUEST.p*.md in order, one page at a time ({entry['page_count']} pages). "
                "See PAGE_INDEX.json for the ordered paths.\n"
            ).encode()
        _write_new(local, data)
        if self.files:
            _write_index(self.root, self.files, self.reserved)


@dataclass(frozen=True)
class _IndexedFolder:
    path: Path
    index: PageIndex


def build_truncated_retry_prompt(bundle: Path, base_prompt: str | None = None) -> str:
    prompt = PROMPT if base_prompt is None else base_prompt
    prompt += (
        f"\nA previous read exceeded the {OUTPUT_BYTES}-byte output limit. "
        f"Read individual pages of at most {PAGE_BYTES} bytes one at a time."
    )
    path = bundle / PAGE_INDEX_NAME
    if not path.is_file():
        return prompt
    manifest = json.loads(path.read_bytes())
    prompt += "\nSee PAGE_INDEX.json. Read these indexed pages individually in order:"
    if "parts" in manifest:
        names = [f"PAGE_INDEX.p{n:06}.json" for n in range(1, manifest["parts"] + 1)]
        prompt += "\nRead these index parts separately and concatenate in order: "
        prompt += ", ".join(names)
        manifest = json.loads(b"".join((bundle / name).read_bytes() for name in names))
    paths = [page["path"] for entry in manifest["files"] for page in entry["pages"]]
    return prompt + "\n" + "\n".join(json.dumps(name, ensure_ascii=False) for name in paths)


def _bundle_file(
    item: BundleInput,
    pinned: set[Path],
    folder: Path | _IndexedFolder,
    request: Request,
    sources_folder: Path | None = None,
) -> list[tuple[Path, bool]]:
    path = item.path
    run = request.answer.parents[3]
    if not _admitted_input(item, pinned, run, request, sources_folder):
        raise ValueError(f"{item.label} outside pinned files or run-local inputs: {path}")
    data = _read_regular(path, item.label, single_link=item.label == "Previous answer")
    if item.digest and hashlib.sha256(data).hexdigest() != item.digest:
        raise ValueError(f"{item.label} digest changed: {item.path}")
    if isinstance(folder, Path):
        folder = _IndexedFolder(folder, PageIndex(folder))
    make_bundle_directory(folder.path)
    local = folder.path / item.path.name
    if item.label == "Source" and data.startswith(b"%PDF"):
        extract = _verified_pdf_extract(item, run, request)
        if extract is None:
            return folder.index.write(local, data)
        data = extract
        local = folder.path / f"{local.name}.jsonl"
    return folder.index.write(local, data)


def _listed_input(request: Request, section: str, item: BundleInput) -> bool:
    entries = request.record.get(section)
    return isinstance(entries, dict) and entries.get(item.name) == item.digest


def _optional_record(path: Path) -> dict[str, object]:
    try:
        return _read_record(path)
    except FileNotFoundError:
        return {}


def _optional_children(path: Path) -> Iterator[Path]:
    try:
        return path.iterdir()
    except FileNotFoundError:
        return iter(())


def _review_accepts(path: Path, digest: str) -> bool:
    review = _optional_record(path)
    return review.get("response_sha256") == digest and review.get("issues") == []


def _accepted_handoff(item: BundleInput, run: Path) -> bool:
    if not item.path.is_relative_to(run):
        return False
    match = HANDOFF_PATH.fullmatch(item.path.relative_to(run).as_posix())
    if match is None or match[1] != item.name:
        return False
    review = item.path.with_name(f"{match[2]}.review.json")
    if _review_accepts(review, item.digest):
        return True
    # The launcher locates handoffs by content digest across fingerprints.
    for folder in _optional_children(item.path.parent.parent):
        if (
            not re.fullmatch(r"[0-9a-f]{64}", folder.name)
            or folder.is_symlink()
            or not folder.is_dir()
        ):
            continue
        for candidate in _optional_children(folder):
            if (
                candidate != review
                and re.fullmatch(r"[1-9][0-9]*\.review\.json", candidate.name)
                and _review_accepts(candidate, item.digest)
            ):
                return True
    return False


def _pinned_news_pack(workflow: dict[str, object], pinned: set[Path]) -> bool:
    sources = workflow.get("sources")
    sealed = sources.get(NEWS_PACK_SEALED_NAME) if isinstance(sources, dict) else None
    digest = sealed.get("sha256") if isinstance(sealed, dict) else None
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        return False
    return any(
        hashlib.sha256(_read_regular(path, "Pinned news pack")).hexdigest() == digest
        for path in pinned
        if path.name == NEWS_PACK_FILENAME
    )


def _pinned_extract(
    item: BundleInput,
    pinned: set[Path],
    run: Path,
    request: Request,
    sources_folder: Path | None,
) -> bool:
    if sources_folder is None or not item.name.endswith(".jsonl"):
        return False
    name = item.name.removesuffix(".jsonl")
    original = Path(name)
    relative = f"source-text/{item.name}"
    if (
        original.suffix.lower() not in CONVERTED_SUFFIXES
        or original.is_absolute()
        or original.as_posix() != name
        or ".." in original.parts
        or item.path != run / relative
        or not _listed_input(request, "sources", item)
    ):
        return False
    if (sources_folder / original).resolve() not in pinned:
        return False
    sources = _optional_record(run / "workflow.json").get("sources")
    return isinstance(sources, dict) and sources.get(item.name) == {
        "path": relative,
        "sha256": item.digest,
    }


def _admitted_input(
    item: BundleInput,
    pinned: set[Path],
    run: Path,
    request: Request,
    sources_folder: Path | None = None,
) -> bool:
    if item.label == "Previous answer":
        return item == request.previous_answer and item.path.is_relative_to(run)
    if item.label == "Handoff":
        return _listed_input(request, "handoffs", item) and _accepted_handoff(item, run)
    if item.label == "Source" and (request.module, item.name) == ("CP-NEWS", NEWS_PACK_VIEW_NAME):
        if item.path != run / "inputs" / NEWS_PACK_VIEW_NAME or not _listed_input(
            request, "sources", item
        ):
            return False
        workflow = _optional_record(run / "workflow.json")
        return _pinned_news_pack(workflow, pinned)
    if item.label == "Source" and item.path.is_relative_to(run / "source-text"):
        return _pinned_extract(item, pinned, run, request, sources_folder)
    return item.path in pinned or (
        item.label == "Method" and item.path == run / "instructions" / f"{request.module}.md"
    )


def _build_bundle(
    request: Request,
    pinned: set[Path],
    bundle: Path,
    sources_folder: Path | None = None,
    *,
    message_only: bool = False,
) -> None:
    lines = [f"Answer needed: {request.module}, attempt {request.attempt}"]
    previous = request.previous_answer
    inputs = request.inputs if previous is None else [*request.inputs, previous]
    reserved = {bundle / f"input-{n}" for n in range(1, len(inputs) + 1)}
    reserved.update(bundle / f"input-{n}" / item.path.name for n, item in enumerate(inputs, 1))
    manifest = PageIndex(bundle, reserved=reserved)
    for index, item in enumerate(inputs, 1):
        folder = _IndexedFolder(bundle / f"input-{index}", manifest)
        pages = _bundle_file(item, pinned, folder, request, sources_folder)
        location = f" {item.name} sha256 {item.digest} at" if item.name else ""
        lines.append(f"{item.label}:{location}")
        if len(pages) > 1:
            entry = manifest.files[-1]
            lines.append(f"  {len(pages)} pages, {entry['total_bytes']} bytes total")
        for page, continuation in pages:
            name = str(page.relative_to(bundle))
            kind = "answer" if item.label == "Previous answer" else "source"
            note = f" (continuation of preceding {kind} line)" if continuation else ""
            lines.append(f"  {json.dumps(name, ensure_ascii=False)}{note}")
    if previous is not None and message_only:
        lines.append(
            "This is your previous answer. Read every page of it, one page at a time. "
            "Correct every fault listed under Feedback. "
            "Keep everything else exactly as it is. "
            "Return the complete corrected answer, not a list of changes, as your final message."
        )
    elif previous is not None:
        lines.append(
            "This is your previous answer. Read every page of it, one page at a time. "
            "Correct every fault listed under Feedback by editing a copy with a script. "
            "Keep everything else exactly as it is. "
            "To return the complete corrected answer, not a list of changes, "
            f"write it to `{RETRY_ANSWER}` in this bundle and reply `Done.`"
        )
    lines.extend(request.feedback)
    manifest.finish("\n".join(lines) + "\n")


@dataclass
class CommandAudit:
    bundle: Path
    cwds: set[Path]
    outside: set[str]
    suspects: set[str] = field(default_factory=set)
    loop_vars: list[str] = field(default_factory=list)
    compound: bool = False
    executable_context: bool = True
    unaudited: bool = False
    stdin_tools: set[str] = field(default_factory=set)


def _unverifiable(construct: str) -> UnverifiableCommand:
    return UnverifiableCommand(f"Codex command uses an unverifiable shell construct: {construct}")


def _outside_operand(raw: str) -> OutsideBundle:
    return OutsideBundle(
        f"Codex command names an unverifiable path outside the bundle: {raw}", path=raw
    )


def _expansions(word: str) -> str | None:
    """Check a raw shell word before unquoting and return any whole-word variable."""
    if variable := LOOP_VARIABLE.fullmatch(word):
        return variable[2] or variable[3]
    quote = ""
    chars = iter(enumerate(word))
    for index, char in chars:
        if char == quote:
            quote = ""
        elif quote == "'":
            continue
        elif char == "\\":
            next(chars, None)
        elif not quote and char in "'\"":
            quote = char
        elif not quote and char == "~":
            raise _outside_operand(word[index:])
        elif _shell_hazard(word, index, quote):
            raise _unverifiable(word)
    return None


def _shell_hazard(word: str, index: int, quote: str) -> bool:
    char = word[index]
    if char == "\x60":
        return True
    if char == "$":
        following = word[index + 1 : index + 2]
        return bool(following and following != quote)
    return not quote and char == "{" and word != "{"


def _opaque_group_end(command: str, position: int) -> int:
    """Find a balanced group boundary without interpreting the group as commands."""
    depth = 1
    while match := SHELL_LEXEME.match(command, position):
        if match.lastgroup in OPAQUE_GROUP_OPENERS or match[0] == "(":
            depth += 1
        elif match[0] == ")":
            depth -= 1
            if not depth:
                return match.end()
        position = match.end()
    raise _unverifiable("unclosed parenthesis")


def _command_words(command: str) -> Iterator[tuple[str, str, int]]:
    position = 0
    while position < len(command):
        match = SHELL_LEXEME.match(command, position)
        if match is None:
            raise _unverifiable(command[position : position + 64])
        kind, raw = match.lastgroup, match[0]
        if kind in OPAQUE_GROUP_OPENERS or (
            raw == "(" and position and command[position - 1] not in " \t\r\n;|&("
        ):
            end = _opaque_group_end(command, match.end())
            group = "short_loop" if kind == "short_loop_open" else "opaque"
            yield group, command[position:end], position
            position = end
            continue
        if kind and kind != "space":
            yield kind, raw, position
        position = match.end()


def _strip_continuation(match: re.Match[str]) -> str:
    return "" if match[0] == "\\\n" else match[0]


def _join_shell_lines(command: str) -> str:
    def join(match: re.Match[str]) -> str:
        if match[0].startswith('"'):
            return SHELL_DOUBLE_ESCAPE.sub(_strip_continuation, match[0])
        return _strip_continuation(match)

    return SHELL_QUOTED_OR_ESCAPED.sub(join, command)


def _segments(command: str) -> Iterator[tuple[list[str], list[str], str, bool]]:
    """Split commands and preserve redirection targets without changing command position."""
    words: list[str] = []
    redirects: list[str] = []
    target = False
    opaque = False
    start = 0
    for kind, raw, offset in _command_words(command):
        if kind == "short_loop":
            if "in" in raw.partition("(")[0].split()[1:]:
                raise _unverifiable("for/foreach name list ending in in")
            kind = "opaque"
            if not opaque and not target and all(word in RESERVED_WORDS for word in words):
                # End the opaque header here so the body starts a new command.
                kind, raw, offset = "separator", "", offset + len(raw)
                opaque = True
        if kind == "opaque":
            opaque = True
            target = False
        elif target:
            if kind != "word":
                raise _unverifiable("redirection without a target")
            redirects.append(raw)
            target = False
        elif kind == "redirect":
            if "<<" in raw:
                raise _unverifiable("here-document")
            target = True
        elif kind == "separator":
            yield words, redirects, command[start:offset], opaque
            words, redirects = [], []
            start = offset + len(raw)
            opaque = False
        else:
            words.append(raw)
    if target:
        raise _unverifiable("redirection without a target")
    yield words, redirects, command[start:], opaque


def _checked_word(raw: str, audit: CommandAudit) -> str:
    variable = _expansions(raw)
    if variable is not None and variable not in audit.loop_vars:
        raise _unverifiable(raw)
    return shlex.split(raw)[0]


def _stdin_pipe_tools(script: str) -> set[str]:
    """Tools that a pipe feeds and that name `-` as an operand (their stdin)."""
    tools: set[str] = set()
    words: list[str] = []
    piped = target = False
    try:
        for kind, raw, _ in [*_command_words(script), ("separator", ";", len(script))]:
            if kind == "separator":
                if piped and "-" in words[1:]:
                    tools.add(Path(words[0]).name)
                words, piped = [], raw in ("|", "|&")
            elif kind == "redirect":
                target = True
            elif target or kind != "word":
                target = False
            else:
                words.append(raw)
    except UnverifiableCommand:
        return set()
    return tools


def _audit_script(script: str, audit: CommandAudit) -> None:
    seen_command = False
    script = _join_shell_lines(script)
    audit.stdin_tools |= _stdin_pipe_tools(script)
    try:
        for words, redirects, raw, opaque in _segments(script):
            if not (words or redirects or opaque):
                continue
            audit.compound |= seen_command
            seen_command = True
            _audit_shell_segment(words, redirects, raw, opaque, audit)
    except UnverifiableCommand:
        _audit_shell_segment([], [], script, True, audit)


def _audit_shell_segment(
    words: list[str], redirects: list[str], raw: str, opaque: bool, audit: CommandAudit
) -> None:
    if not opaque:
        try:
            for target in redirects:
                _audit_operand(_checked_word(target, audit), target, audit)
            _audit_segment(words, audit)
            return
        except UnverifiableCommand:
            pass  # The raw scan below records the unaudited segment.
        except OutsideBundle as error:
            if error.path is None:
                raise
            audit.suspects.add(error.path)
    audit.unaudited = True
    audit.suspects.update(_check_raw_command_paths(raw, audit.bundle))


def _command_start(raw_words: list[str], audit: CommandAudit) -> list[str]:
    for index, raw in enumerate(raw_words):
        word = _checked_word(raw, audit)
        if raw == "done":
            if audit.loop_vars:
                audit.loop_vars.pop()
        elif word in PRECOMMAND_MODIFIERS or raw in RESERVED_WORDS:
            continue
        elif ASSIGNMENT.match(raw):
            name = word.partition("=")[0]
            if name in audit.loop_vars:
                raise _unverifiable(name + "=")
            _audit_operand(word, raw, audit)
        else:
            return raw_words[index:]
    return []


def _audit_segment(raw_words: list[str], audit: CommandAudit) -> None:
    raw_words = _command_start(raw_words, audit)
    if not raw_words:
        return
    if LOOP_VARIABLE.fullmatch(raw_words[0]):
        raise _unverifiable(raw_words[0])
    words = [_checked_word(raw, audit) for raw in raw_words]
    head, *args = words
    executable = _executable_index(words)
    tool_execution = audit.executable_context and TOOL_EXECUTABLE.fullmatch(words[executable])
    if not (executable == 0 and tool_execution):
        _audit_operand(head, raw_words[0], audit)
    command = Path(head).name or head
    if tool_execution:
        _audit_operands(words, raw_words, audit, executable)
    elif raw_words[0] == "for":
        _audit_for(args, raw_words[1:], audit)
    elif command == "cd":
        _audit_cd(args, audit)
    elif command in UNVERIFIABLE_COMMANDS or head == ".":
        if command == "env":
            _audit_env_assignments(args, raw_words[1:], audit)
        raise _unverifiable(command)
    elif command == "set":
        _audit_set(args)
    else:
        _audit_operands(words, raw_words, audit, executable)


def _executable_index(words: list[str]) -> int:
    """Find the executable of simple exec, nice and env invocations."""
    head = words[0]
    if head in {"exec", "nice", "/usr/bin/nice"} and len(words) > 1:
        return 1
    if head in {"env", "/usr/bin/env"}:
        return next(
            (index for index in range(1, len(words)) if not ASSIGNMENT.match(words[index])), 0
        )
    return 0


def _audit_env_assignments(args: list[str], raw_args: list[str], audit: CommandAudit) -> None:
    for word, raw in zip(args, raw_args, strict=True):
        if not ASSIGNMENT.match(word):
            return
        _audit_operand(word, raw, audit)


def _audit_for(args: list[str], raw_args: list[str], audit: CommandAudit) -> None:
    if len(args) < 2 or re.fullmatch(SHELL_NAME, args[0]) is None or args[1] != "in":
        raise _unverifiable("for without an explicit word list")
    for word, raw in zip(args[2:], raw_args[2:], strict=True):
        _audit_operand(word, raw, audit)
    audit.loop_vars.append(args[0])


def _audit_set(args: list[str]) -> None:
    if not args:
        raise _unverifiable("set without options")
    for index, word in enumerate(args):
        if word == "pipefail" and index and args[index - 1].endswith("o"):
            continue
        if not SAFE_SET.fullmatch(word) or (
            word.endswith("o") and args[index + 1 : index + 2] != ["pipefail"]
        ):
            raise _unverifiable(f"set {' '.join(args)}")


def _audit_cd(args: list[str], audit: CommandAudit) -> None:
    if not args:
        raise OutsideBundle("Codex cd without a target defaults to the home directory", path="cd")
    if len(args) != 1 or not args[0] or re.search(r"^-|[$*?\[\]]", args[0]):
        raise _unverifiable("cd without one literal bundle target")
    targets = {(cwd / args[0]).resolve() for cwd in audit.cwds}
    if any(not target.is_relative_to(audit.bundle) for target in targets):
        raise OutsideBundle(f"Codex cd target is outside the bundle: {args[0]}", path=args[0])
    audit.cwds.update(targets)


def _audit_operands(
    words: list[str], raw_words: list[str], audit: CommandAudit, executable: int
) -> None:
    interpreter = words[executable]
    python_script = (
        audit.executable_context
        and words[executable + 1 : executable + 2] == ["-c"]
        and PYTHON_INTERPRETER.fullmatch(interpreter)
    )
    index = 0
    while index < len(words):
        word = words[index]
        is_tool = (
            audit.executable_context and index == executable and TOOL_EXECUTABLE.fullmatch(word)
        )
        if index and not is_tool:
            operand = (
                _mask_python_tools(word) if python_script and index == executable + 2 else word
            )
            _audit_operand(operand, raw_words[index], audit)
        if Path(word).name in SHELLS:
            flags, script = words[index + 1 : index + 2], words[index + 2 : index + 3]
            if flags and script and SHELL_SCRIPT_FLAG.fullmatch(flags[0]):
                if index == 0 and len(words) != 3:
                    raise _unverifiable("arguments after a shell -c script")
                nested = CommandAudit(
                    audit.bundle,
                    set(audit.cwds),
                    audit.outside,
                    suspects=audit.suspects,
                    executable_context=audit.executable_context and index == executable,
                )
                _audit_script(script[0], nested)
                audit.compound |= nested.compound
                audit.unaudited |= nested.unaudited
                audit.stdin_tools |= nested.stdin_tools
                index += 3
                continue
            if index == 0:
                raise _unverifiable(f"{word} without a -c script")
        index += 1


def _mask_python_tools(script: str) -> str:
    """Mask only exact executable literals passed directly to an unmodified subprocess."""
    if not any(folder in script for folder in TOOL_DIRS):
        return script
    try:
        tree = ast.parse(script)
    except SyntaxError:
        return script
    nodes = list(ast.walk(tree))
    if not any(_subprocess_import(node) for node in tree.body) or any(
        _subprocess_rebound(node) for node in nodes
    ):
        return script
    accepted_names = {_accepted_subprocess_call(node) for node in nodes}
    if any(
        isinstance(node, ast.Name) and node.id == "subprocess" and node not in accepted_names
        for node in nodes
    ):
        return script
    source = script.encode()
    # AST column offsets count UTF-8 bytes, including for non-ASCII script text.
    starts = [0, *(newline.end() for newline in re.finditer(rb"\r\n?|\n", source))]
    masked = bytearray(source)
    for node in nodes:
        tool = _subprocess_tool_literal(node)
        if tool is None:
            continue
        literal, path = tool
        if literal.end_lineno is None or literal.end_col_offset is None:
            continue
        start = starts[literal.lineno - 1] + literal.col_offset + 1
        end = starts[literal.end_lineno - 1] + literal.end_col_offset - 1
        if source[start:end] == path.encode():
            masked[start:end] = b" " * (end - start)
    return masked.decode()


def _subprocess_import(node: ast.AST) -> bool:
    return isinstance(node, ast.Import) and any(
        alias.name == "subprocess" and alias.asname is None for alias in node.names
    )


def _subprocess_rebound(node: ast.AST) -> bool:
    match node:
        case (
            ast.Name(id="subprocess", ctx=ast.Store() | ast.Del())
            | ast.Attribute(value=ast.Name(id="subprocess"), ctx=ast.Store() | ast.Del())
            | ast.Attribute(attr="subprocess")
            | ast.alias(asname="subprocess")
            | ast.alias(name="subprocess", asname=str())
            | ast.arg(arg="subprocess")
            | ast.ExceptHandler(name="subprocess")
            | ast.FunctionDef(name="subprocess")
            | ast.AsyncFunctionDef(name="subprocess")
            | ast.ClassDef(name="subprocess")
            | ast.MatchAs(name="subprocess")
            | ast.MatchStar(name="subprocess")
            | ast.MatchMapping(rest="subprocess")
        ):
            return True
        case ast.ImportFrom(module=module, names=names):
            return (module or "").partition(".")[0] == "subprocess" or any(
                alias.asname is None and alias.name in {"subprocess", "*"} for alias in names
            )
        case ast.MatchClass(kwd_attrs=attributes):
            return "subprocess" in attributes
        case _:
            return False


def _accepted_subprocess_call(node: ast.AST) -> ast.Name | None:
    match node:
        case ast.Call(
            func=ast.Attribute(
                value=ast.Name(id="subprocess", ctx=ast.Load()) as name, attr=method
            ),
            args=[ast.List()],
            keywords=keywords,
        ) if method in SUBPROCESS_CALLS and all(
            keyword.arg in SUBPROCESS_KEYWORDS for keyword in keywords
        ):
            return name
    return None


def _subprocess_tool_literal(node: ast.AST) -> tuple[ast.Constant, str] | None:
    match node:
        case ast.Call(
            args=[ast.List(elts=[ast.Constant(value=str() as path) as literal, *_])],
        ) if TOOL_EXECUTABLE.fullmatch(path) and _accepted_subprocess_call(node) is not None:
            return literal, path
    return None


def _absolute_tokens(text: str) -> Iterator[str]:
    for match in PATH_TOKEN.finditer(text):
        yield match[1]


def _allowed_absolute(token: str, bundle: Path) -> bool:
    path = Path(token)
    if path in SYSTEM_FILES:
        return True
    lexical = Path(posixpath.normpath("/" + token.lstrip("/")))
    if lexical.is_relative_to("/dev/fd") or lexical.is_relative_to("/proc"):
        # on Linux each resolves to this process's own open file
        return False
    resolved = path.resolve()
    return resolved.is_relative_to(bundle) or (
        any(path.is_relative_to(root) for root in SYSTEM_DIRS)
        and any(resolved.is_relative_to(root) for root in SYSTEM_DIRS)
    )


def _root(token: str) -> str:
    return token[1:].partition("/")[0]


def _normalise_operand(path: str) -> str:
    if path.startswith("/"):
        path = "/" + path.lstrip("/")
    return os.path.normpath(path)


def _absolute_glob_escapes(path: str, offset: int, bundle: Path) -> bool:
    # A basename prefix alone could also select a sibling of the bundle.
    directory = path[:offset].rpartition("/")[0] or "/"
    return not Path(directory).resolve().is_relative_to(bundle)


def _check_operand_glob(raw: str, path: str, bundle: Path) -> None:
    if not path or not GLOB_CHAR.search(path):
        return
    # Mask literal metacharacters before unquoting so offsets still match path.
    masked = SHELL_QUOTED_OR_ESCAPED.sub(lambda match: match[0].translate(LITERAL_GLOBS), raw)
    shape = shlex.split(masked)[0][-len(path) :]
    if not (glob := GLOB_CHAR.search(shape)):
        return
    if path.startswith("/") and _absolute_glob_escapes(path, glob.start(), bundle):
        raise _outside_operand(path)
    if any(
        part.startswith(".") and part != ".." and fnmatchcase("..", part)
        for part in shape.split("/")
    ):
        raise _unverifiable(raw)


def _audit_absolute(path: str, audit: CommandAudit) -> None:
    normalised = _normalise_operand(path)
    root = _root(normalised)
    literal = "/" + path.lstrip("/")
    if normalised == "/" or (
        (root.casefold() in MACHINE_ROOTS or os.path.lexists(f"/{root}"))
        and (
            not _allowed_absolute(normalised, audit.bundle)
            or (literal != normalised and not _allowed_absolute(literal, audit.bundle))
        )
    ):
        audit.outside.add(normalised)


def _audit_operand(word: str, raw: str, audit: CommandAudit) -> None:
    operand = GLUED_OPTION.sub("", word)
    key, equals, value = operand.partition("=")
    if equals and key.casefold() == "cdpath":
        raise _unverifiable("CDPATH=")
    path = value if equals and (key.startswith("-") or key.isidentifier()) else operand
    if path.casefold().startswith("file://"):
        raise _outside_operand(path)
    _check_operand_glob(raw, path, audit.bundle)
    if path.startswith("/"):
        # A slash before an anchored expression can be a pattern delimiter.
        if path.startswith("/^"):
            audit.suspects.add("/")
        _audit_absolute(path, audit)
        return
    # Keep checks for literal paths embedded in tool arguments, such as a
    # quoted path inside an interpreter expression.
    for token in _absolute_tokens(operand):
        _audit_absolute(token, audit)
    if PARENT_COMPONENT.search(path) and any(
        not (cwd / path).resolve().is_relative_to(audit.bundle) for cwd in audit.cwds
    ):
        audit.outside.add(_normalise_operand(path))


def _output_path_pattern(bundle: Path) -> re.Pattern[str]:
    root = str(bundle)
    if not any(char.isspace() for char in root):
        return PATH_TOKEN
    exact_prefix = rf"{re.escape(root)}(?:/{PATH_CHARS}*)?(?!{PATH_CHARS})"
    return re.compile(rf"{PATH_BOUNDARY}({exact_prefix}|{UNSPACED_PATH})")


def _check_raw_command_paths(command: str, bundle: Path) -> set[str]:
    paths = {match["path"] for match in UNQUOTED_TILDE.finditer(command) if match["path"]}
    first_word = len(command) - len(command.lstrip(" \t"))
    tool = RAW_TOOL_WORD.match(command, first_word)
    command = re.sub(r"\\(.)", r"\1", command, flags=re.DOTALL)
    audit = CommandAudit(bundle, set(), paths)
    for match in _raw_absolute_pattern(bundle).finditer(command):
        path = match[1]
        glob = GLOB_CHAR.search(path)
        if glob and _absolute_glob_escapes(path, glob.start(), bundle):
            paths.add(path)
        elif tool is None or match.span(1) != tool.span():
            _audit_absolute(path, audit)
    if RAW_CD.search(command):
        paths.add("cd")
    if RAW_PARENT.search(command):
        paths.add("..")
    return paths


def _raw_absolute_pattern(bundle: Path) -> re.Pattern[str]:
    root = str(bundle)
    if not any(char.isspace() for char in root):
        return RAW_ABSOLUTE
    suffix = rf"(?:{RAW_PATH_CHAR})*"
    exact_prefix = rf"{re.escape(root)}(?:/{suffix})?(?!{RAW_PATH_CHAR})"
    return re.compile(rf"{RAW_PATH_START}({exact_prefix}|/{suffix})")


def _check_output(
    output: str, bundle: Path, audit: CommandAudit, *, allow_fd_notice: bool
) -> tuple[set[str], bool]:
    operands, unaudited = audit.outside, audit.unaudited
    denied: set[str] = set()
    saw_denial = False
    pattern = _output_path_pattern(bundle)
    for line in output.splitlines():
        if any(diagnostic.fullmatch(line) for diagnostic in NON_READ_DIAGNOSTICS):
            continue
        if allow_fd_notice and FD_ACCESS_ERROR.fullmatch(line):
            continue
        if (stdin := STDIN_ACCESS_ERROR.fullmatch(line)) and stdin[1] in audit.stdin_tools:
            continue
        suffix = DENIAL_SUFFIX.fullmatch(line)
        match = suffix or DENIAL_PREFIX.fullmatch(line)
        if match or DENIAL_LINE.search(line.strip()):
            saw_denial = True
            if unaudited:
                raise OutsideBundle(f"Codex unaudited command reports a denied read: {line}")
        if match:
            start, end = match.span(1)
            if suffix and (quoted := QUOTED_DENIAL.fullmatch(match[1])):
                start, end = start + quoted.start(1), start + quoted.end(1)
            path = _normalise_operand(line[start:end])
            if path.startswith("/") or path in operands:
                denied.add(path)
                line = f"{line[:start]} {line[end:]}"
        for token in pattern.finditer(line):
            if _outside_output_path(token[1], bundle):
                raise OutsideBundle(f"Codex output names a path outside the bundle: {token[1]}")
    return denied, saw_denial


def _check_command(
    command: str,
    output: str,
    bundle: Path,
    cwd: Path,
    *,
    unaudited_commands: list[str] | None = None,
) -> list[str]:
    result = Telemetry()
    if unaudited_commands is not None:
        result.unaudited_commands = unaudited_commands
    return _audit_command(command, output, bundle, cwd, result)


def _audit_command(
    command: str, output: str, bundle: Path, cwd: Path, result: Telemetry
) -> list[str]:
    """Audit shell operands and output paths. The filesystem profile enforces access."""
    audit = CommandAudit(bundle, {cwd}, set())
    _audit_script(command, audit)
    # One output stream cannot say which tool wrote a `-` notice, so accept it
    # only when the command text holds a single standalone `-`.
    if len(STANDALONE_DASH.findall(command)) != 1:
        audit.stdin_tools.clear()
    audit.stdin_tools &= STDIN_DASH_TOOLS
    if audit.unaudited:
        result.unaudited_commands.append(command)
    # A descriptor named by the command can refer to a regular file.
    allow_fd_notice = (
        audit.unaudited and ("<(" in command or ">(" in command) and "/dev/fd/" not in command
    )
    denied, saw_denial = _check_output(output, bundle, audit, allow_fd_notice=allow_fd_notice)
    # A compound command shares one output stream, so a denial line cannot
    # establish which of its commands emitted that line.
    unaccounted = audit.outside if audit.compound else audit.outside - denied
    if unaccounted and saw_denial:
        raise OutsideBundle(f"Codex event names a path outside the bundle: {min(unaccounted)}")
    result.outside_path_suspects.extend(sorted(audit.suspects | unaccounted))
    return sorted(
        (audit.outside & denied) | {path for path in denied if _outside_output_path(path, bundle)}
    )


def _outside_output_path(token: str, bundle: Path) -> bool:
    return (
        token.startswith("/")
        and _root(token).casefold() in OUTPUT_ROOTS
        and not _allowed_absolute(token, bundle)
    )


def _bundle_path(path: Path, bundle: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(bundle):
        raise OutsideBundle(f"Codex event names a path outside the bundle: {path}")
    return resolved


def _event_row(line: str) -> dict[str, Any]:
    row = json.loads(line)
    if not isinstance(row, dict):
        raise TypeError("Codex event must be a JSON object")
    return row


def _read_item(
    item: dict[str, Any],
    kind: str,
    bundle: Path,
    result: Telemetry,
    pending: dict[str, dict[str, Any]],
) -> None:
    item_type = item.get("type")
    if not isinstance(item_type, str):
        raise TypeError(f"invalid Codex item type: {item_type!r}")
    if "compact" in item_type.lower():
        result.compacted = True
        return
    if item_type not in KNOWN_ITEMS:
        raise ValueError(f"unknown Codex item type: {item_type}")
    if item_type == "error":
        raise ValueError(f"Codex error item: {item.get('message')}")
    if item_type != "command_execution":
        return
    _read_command(item, kind, bundle, result, pending)


def _read_command(
    item: dict[str, Any],
    kind: str,
    bundle: Path,
    result: Telemetry,
    pending: dict[str, dict[str, Any]],
) -> None:
    identity = item.get("id")
    if not isinstance(identity, str) or not identity:
        raise ValueError("Codex command event has no item id")
    if kind == "item.started":
        if identity in pending:
            raise ValueError(f"duplicate Codex command start: {identity}")
        pending[identity] = item
        return
    started = pending.pop(identity, None)
    if started is not None and (
        started.get("command") != item.get("command")
        or started.get("cwd", ".") != item.get("cwd", ".")
    ):
        raise ValueError(f"Codex command completion differs from its start: {identity}")
    _audit_item(item, bundle, result, completed=True)


def _audit_item(item: dict[str, Any], bundle: Path, result: Telemetry, *, completed: bool) -> None:
    command = item.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ValueError("Codex command event has no command")
    cwd = item.get("cwd", ".")
    if not isinstance(cwd, str):
        raise TypeError("Codex command cwd must be a string")
    output = item.get("aggregated_output") if completed else ""
    if not isinstance(output, str):
        raise TypeError("completed Codex command has no aggregated_output")
    actual_cwd = _bundle_path(bundle / cwd, bundle)
    result.blocked_read.extend(_audit_command(command, output, bundle, actual_cwd, result))
    if completed:
        _watch_output(output.encode("utf-8"), result.truncated_outputs)


def _usage(event: dict[str, Any], result: Telemetry) -> None:
    usage = event.get("usage")
    if not isinstance(usage, dict):
        raise TypeError("completed Codex turn has no token usage")
    fields = {"input_tokens": "tokens_in", "output_tokens": "tokens_out"}
    if "cached_input_tokens" in usage:
        fields["cached_input_tokens"] = "cached_tokens_in"
    for key, field_name in fields.items():
        amount = usage.get(key)
        if type(amount) is not int or amount < 0:
            raise ValueError(f"invalid Codex token count: {key}")
        setattr(result, field_name, (getattr(result, field_name) or 0) + amount)


def _observe_route(event: dict[str, Any], result: Telemetry) -> None:
    for field_name, key in (
        ("model", "model"),
        ("effort", "reasoning_effort"),
        ("tier", "service_tier"),
    ):
        value = event.get(key)
        if isinstance(value, str):
            observed = "fast" if key == "service_tier" and value == "priority" else value
            result.observed[field_name] = observed


def _scan_events(events: Path, bundle: Path, result: Telemetry) -> bool:
    """Audit the stream and report whether a reconnect still awaits turn completion."""
    pending: dict[str, dict[str, Any]] = {}
    reconnect_pending = False
    with events.open(encoding="utf-8") as stream:
        for line in stream:
            event = _event_row(line)
            kind = event.get("type")
            if not isinstance(kind, str):
                raise TypeError(f"invalid Codex event type: {kind!r}")
            if "compact" in kind.lower():
                result.compacted = True
            elif kind not in KNOWN_EVENTS:
                message = event.get("message")
                if kind == "error" and isinstance(message, str) and RECONNECT_NOTICE.match(message):
                    result.reconnects += 1
                    reconnect_pending = True
                    continue
                raise ValueError(f"unknown Codex event type: {kind}")
            if kind == "turn.completed":
                _usage(event, result)
                reconnect_pending = False
            if kind.startswith("item."):
                item = event.get("item")
                if not isinstance(item, dict):
                    raise TypeError(f"Codex {kind} event has no item")
                _read_item(item, kind, bundle, result, pending)
            if kind in {"thread.started", "turn.started"}:
                _observe_route(event, result)
    for item in pending.values():
        _audit_item(item, bundle, result, completed=False)
    if result.compacted:
        raise ValueError("Codex compacted this call")
    return reconnect_pending


@dataclass
class TruncatedOutput:
    data: bytes
    start: int
    uncovered: bytearray

    @classmethod
    def from_output(cls, output: bytes) -> TruncatedOutput:
        # Include complete lines that intersect the omitted middle, even at its edges.
        start = output.rfind(b"\n", 0, VISIBLE_BYTES) + 1
        newline = output.find(b"\n", len(output) - VISIBLE_BYTES - 1)
        end = len(output) if newline < 0 else newline + 1
        return cls(output, start, bytearray(b"\x01") * (end - start))

    def cover(self, output: bytes) -> None:
        needle = output.removesuffix(b"\n") or output
        if len(needle) < MIN_COVER and self.data.count(needle) != 1:
            return
        window = self._whole_match(needle, len(needle) != len(output))
        if window is None:
            window = self._overhanging_match(needle)
        if window is not None:
            left, right = window
            self.uncovered[left:right] = b"\0" * (right - left)

    def _whole_match(self, needle: bytes, include_newline: bool) -> tuple[int, int] | None:
        # ponytail: each reread uses at most 1,000 finds, each followed by a count over
        # at most OUTPUT_BYTES bytes, plus at most OUTPUT_BYTES suffix anchor checks.
        size = len(self.uncovered)
        position = max(0, self.start - len(needle) + 1)
        best = None
        most_new = 0
        for _ in range(MAX_CANDIDATES):
            found = self.data.find(needle, position)
            if not 0 <= found < self.start + size:
                break
            end = found + len(needle)
            if include_newline and self.data[end : end + 1] == b"\n":
                end += 1
            left = max(0, found - self.start)
            right = min(end - self.start, size)
            new = self.uncovered.count(1, left, right)
            if new > most_new:
                best = (left, right)
                most_new = new
            last_covered = self.uncovered.rfind(0, left, right)
            if last_covered < 0:
                break
            # Any later match starting through this byte still contains it.
            position = max(found + 1, self.start + last_covered + 1)
        return best

    def _overhanging_match(self, needle: bytes) -> tuple[int, int] | None:
        anchor = self.data[-MIN_COVER:]
        stop = len(needle) - 1
        while (index := needle.rfind(anchor, 0, stop)) >= 0:
            length = index + MIN_COVER
            if self.data.endswith(needle[:length]):
                left = max(0, len(self.data) - length - self.start)
                right = len(self.uncovered)
                return (left, right) if left < right else None
            stop = length - 1
        return None


def _watch_output(output: bytes, truncated: list[TruncatedOutput]) -> None:
    if len(output) > OUTPUT_BYTES:
        truncated.append(TruncatedOutput.from_output(output))
    elif output and truncated:
        for earlier in truncated:
            earlier.cover(output)
        truncated[:] = [earlier for earlier in truncated if 1 in earlier.uncovered]


def _codex_argv(
    route: CodexRoute, bundle: Path, answer: Path, *, log_dir: Path | None = None
) -> list[str]:
    permissions = {
        ":root": "read",
        "/Users": "deny",
        "/Volumes": "deny",
        "/private/tmp": "deny",
        "/tmp": "deny",
        "/private/var/folders": "deny",
        "/var/folders": "deny",
        **({str(log_dir): "deny"} if log_dir is not None else {}),
        str(bundle): "read",
        str(bundle / ".tmp"): "write",
    }
    entries = [
        f"{json.dumps(path, ensure_ascii=False)} = {json.dumps(mode)}"
        for path, mode in permissions.items()
    ]
    filesystem = ", ".join(entries)
    settings = (
        f"model_reasoning_effort={route.effort}",
        'approval_policy="never"',
        'web_search="disabled"',
        *(f"features.{name}=false" for name in DISABLED_FEATURES),
        'default_permissions="bundle"',
        f"permissions.bundle.filesystem={{ {filesystem} }}",
    )
    flags = [flag for setting in settings for flag in ("-c", setting)]
    if tier := TIERS.get(route.tier):
        flags.extend(["-c", f'service_tier="{tier}"'])
    return [
        "codex",
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "-m",
        route.model,
        *flags,
        "--skip-git-repo-check",
        "--ephemeral",
        "--json",
        "-C",
        str(bundle),
        "-o",
        str(answer),
        "-",
    ]


def _read_corrected_answer(bundle: Path) -> bytes | None:
    path = bundle / RETRY_ANSWER
    if path.parent.is_symlink():
        raise ValueError(f"Corrected answer directory cannot use symlinks: {path.parent}")
    try:
        return _read_regular(path, "Corrected answer", single_link=True)
    except FileNotFoundError:
        return None


def _read_answer(path: Path, correction_bundle: Path | None) -> tuple[bytes, str]:
    if (
        correction_bundle is not None
        and (data := _read_corrected_answer(correction_bundle)) is not None
    ):
        source = "file"
    elif path.is_file():
        data, source = path.read_bytes(), "message"
    else:
        raise ValueError("empty answer from Codex")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("Codex answer contains invalid UTF-8") from error
    if not text.strip():
        raise ValueError("empty answer from Codex")
    return data, source


def _open_answer_directory(folder: Path) -> int:
    return os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


def _clear_answer_partials(folder: Path) -> None:
    if folder.resolve() != folder:
        raise ValueError(f"launcher request folder changed: {folder}")
    directory = _open_answer_directory(folder)
    try:
        # A stopped driver may leave its temporary name linked to a previous answer.
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in os.listdir(directory):
            if ANSWER_PARTIAL_PATTERN.fullmatch(name):
                info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode):
                    os.unlink(name, dir_fd=directory)
    finally:
        os.close(directory)


def _save_answer(path: Path, data: bytes) -> None:
    if path.resolve() != path:
        raise ValueError(f"launcher Answer: path changed during the Codex call: {path}")
    attempt = path.name.removesuffix(".response.md")
    temporary = path.with_name(ANSWER_PARTIAL.format(attempt=attempt))
    # Protect the fixed temporary name from another driver writing the same request.
    directory = _open_answer_directory(path.parent)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        temporary.unlink(missing_ok=True)
        stream = temporary.open("xb")
        try:
            with stream:
                stream.write(data)
            os.link(temporary, path)
        finally:
            temporary.unlink()
    finally:
        os.close(directory)


def _log_record(path: Path, record: dict[str, object]) -> None:
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(record) + "\n")


@contextmanager
def _call_logs(events: Path, telemetry: Telemetry) -> Iterator[tuple[Path, BinaryIO, BinaryIO]]:
    name = events.name.removesuffix(".events.jsonl").removesuffix(".jsonl")
    for attempt in count(1):
        stem = name if attempt == 1 else f"{name}.{attempt}"
        chosen = events if attempt == 1 else events.with_name(f"{stem}.events.jsonl")
        with ExitStack() as stack:
            try:
                stream = stack.enter_context(chosen.open("xb"))
            except FileExistsError:
                continue
            error_log = events.with_name(f"{stem}.stderr.log")
            try:
                log = stack.enter_context(error_log.open("x+b"))
            except FileExistsError:
                chosen.unlink()
                continue
            try:
                yield chosen, stream, log
            finally:
                if telemetry.events_file is None:
                    chosen.unlink()
                    error_log.unlink()
            return


@overload
def _run_untracked(argv: list[str]) -> subprocess.CompletedProcess[str]: ...


@overload
def _run_untracked(
    argv: list[str], *, prompt: bytes, stdout: BinaryIO, env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess[bytes]: ...


def _run_untracked(
    argv: list[str],
    *,
    prompt: bytes | None = None,
    stdout: BinaryIO | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        argv,
        capture_output=stdout is None,
        encoding="utf-8" if stdout is None else None,
        input=prompt,
        stdout=stdout,
        stderr=None if stdout is None else subprocess.PIPE,
        env=env,
        timeout=timeout,
        check=False,
    )


def call_codex(
    route: CodexRoute,
    bundle: Path,
    events: Path,
    telemetry: Telemetry,
    options: CallOptions = DEFAULT_CALL_OPTIONS,
) -> bytes:
    """Return a checked Codex answer and retain raw events for a caller-provided bundle."""
    bundle_temp = bundle / ".tmp"
    bundle_temp.mkdir(exist_ok=False)
    temp_path = str(bundle_temp)
    env = {key: os.environ[key] for key in CODEX_ENV if key in os.environ}
    env.update(
        XLOOP_CHILD="1",
        TMPDIR=temp_path,
        TMP=temp_path,
        TEMP=temp_path,
        TMPPREFIX=str(bundle_temp / "zsh"),
    )
    prompt = RETRY_PROMPT if options.module_retry else PROMPT
    if options.allow_truncated:
        prompt = build_truncated_retry_prompt(bundle, prompt)
    with tempfile.TemporaryDirectory(prefix="reply-", dir=events.parent) as temp:
        output_path = Path(temp) / "answer.md"
        with _call_logs(events, telemetry) as (saved_events, stream, log):
            if options.start_process is None:
                telemetry.events_file = saved_events.name
            argv = _codex_argv(route, bundle, output_path, log_dir=options.log_dir)
            prompt_bytes = prompt.encode("utf-8")
            started_at = time.monotonic()
            try:
                if options.start_process is None:
                    process = _run_untracked(
                        argv, prompt=prompt_bytes, stdout=stream, env=env, timeout=route.timeout
                    )
                else:
                    with options.start_process(argv, (stream, log), env) as send_and_wait:
                        telemetry.events_file = saved_events.name
                        returncode = send_and_wait(prompt_bytes)
                    stderr = os.pread(log.fileno(), os.fstat(log.fileno()).st_size, 0)
                    process = subprocess.CompletedProcess(argv, returncode, stderr=stderr)
            except subprocess.TimeoutExpired as error:
                if options.start_process is None:
                    telemetry.process_interval = (started_at, time.monotonic())
                    log.write(error.stderr or b"")
                raise
            if options.start_process is None:
                telemetry.process_interval = (started_at, time.monotonic())
                log.write(process.stderr)
        telemetry.exit_code = process.returncode
        message = process.stderr.decode(errors="replace")
        warning = next((line for line in message.splitlines() if CONFIG_WARNING.search(line)), None)
        if warning is not None:
            raise ValueError(f"Codex configuration warning: {warning}")
        reconnect_pending = _scan_events(saved_events, bundle, telemetry)
        if process.returncode:
            raise ValueError(f"Codex exit {process.returncode}: {message.strip()}")
        if reconnect_pending:
            raise ValueError("Codex events have no completed turn usage after the last reconnect")
        answer, telemetry.answer_source = _read_answer(
            output_path, bundle if options.module_retry else None
        )
    if telemetry.tokens_in is None or telemetry.tokens_out is None:
        raise ValueError("Codex events have no completed turn usage")
    if telemetry.truncated_outputs and not options.allow_truncated:
        raise TruncatedRead("truncated read: omitted bytes were absent from later small reads")
    return answer


def _warn_stderr(message: str) -> None:
    """Write a shutdown warning without letting a broken stderr pipe abort child cleanup."""
    try:
        print(message, file=sys.stderr)
    except OSError:
        # Best-effort shutdown logging: a broken or closed stderr must never abort killing
        # remaining children.
        pass


def _kill_group(child: subprocess.Popen[bytes]) -> None:
    """Kill Codex's descendants too: it leads its own session, so its group is its tree."""
    pid = getattr(child, "pid", None)
    # Never signal the driver's own process group.
    if isinstance(pid, int) and pid > 1 and pid != os.getpgrp():
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # the group is already gone: nothing left to kill
        except PermissionError as error:  # e.g. a zombie group: the caller still kills the child
            _warn_stderr(f"host Codex driver: group kill refused: {error}")


@dataclass
class Driver:
    route: CodexRoute
    logs: Path
    pinned: set[Path]
    calls: int = 0
    writer: str | None = None
    sources_folder: Path | None = None
    started: float = field(default_factory=time.monotonic, init=False)
    _call_limit: int = field(default=3, init=False)  # One module's allowance before a batch.
    _lock: Lock = field(default_factory=Lock, init=False)
    _children: set[subprocess.Popen[bytes]] = field(default_factory=set, init=False)
    _interrupted: bool = field(default=False, init=False)
    _deferring_interrupt: bool = field(default=False, init=False)

    def log_launch(
        self, batch: int, exit_code: int, lines: Sequence[str], *, run_directory: Path | None = None
    ) -> None:
        at_seconds = time.monotonic() - self.started
        manifests = [
            line.removeprefix("Manifest:").strip() for line in lines if line.startswith("Manifest:")
        ]
        if not manifests and run_directory is None:
            print(
                "host Codex driver: skipped launch log without a Manifest: line or launcher --out",
                file=sys.stderr,
            )
            return
        for path in manifests:
            _separate_logs(self.logs, _absolute(path).parent.resolve())
        self.logs.mkdir(parents=True, exist_ok=True)
        _log_record(
            self.logs / "driver-launches.jsonl",
            {
                "kind": "launch",
                "batch": batch,
                "exit": exit_code,
                "blocks": [match[1] for line in lines if (match := HEADER.fullmatch(line))],
                "accepted": [
                    line.removeprefix("Accepted:").strip()
                    for line in lines
                    if line.startswith("Accepted:")
                ],
                "at_seconds": at_seconds,
            },
        )

    def call(
        self, request: Request, *, retry: bool, batch: int = 1, started: Event | None = None
    ) -> None:
        name = f"{request.module}-{request.attempt}"
        if retry:
            name += ".retry"
        record: dict[str, object] = {
            "module": request.module,
            "attempt": request.attempt,
            "batch": batch,
            "retry": retry,
            "truncated_unresolved": False,
            "requested_model": self.route.model,
            "requested_effort": self.route.effort,
            "requested_tier": self.route.tier,
            "writer": self.writer,
        }
        if request.previous_answer is not None:
            record["previous_answer_sha256"] = request.previous_answer.digest
        result = Telemetry()
        start_process = None if started is None else partial(self._start_process, started, result)
        start = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="host-", dir=self.logs) as temp:
                bundle = Path(temp) / "bundle"
                bundle.mkdir()
                record["bundle_root"] = str(bundle)
                _clear_answer_partials(request.answer.parent)
                _build_bundle(request, self.pinned, bundle, self.sources_folder)
                if started is None:
                    reserved, limit = self._reserve(1)
                    if not reserved:
                        raise ValueError(f"max calls ({limit}) reached")
                answer = call_codex(
                    self.route,
                    bundle,
                    self.logs / f"{name}.events.jsonl",
                    result,
                    CallOptions(
                        allow_truncated=retry,
                        module_retry=request.attempt > 1,
                        log_dir=self.logs.resolve(),
                        start_process=start_process,
                    ),
                )
            with self._lock:
                self._check_interrupted()
                _save_answer(request.answer, answer)
            record["truncated_unresolved"] = bool(result.truncated_outputs)
        except Exception as error:
            record["error"] = _call_error(error)
            raise
        finally:
            end = time.monotonic()
            interval = result.process_interval
            route_source = (
                "codex events" if result.observed else "unknown: codex exec events carry no route"
            )
            if result.events_file is None:
                route_source = "unknown: codex not called"
            record.update(
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                cached_tokens_in=result.cached_tokens_in,
                compacted=result.compacted,
                reconnects=result.reconnects,
                blocked_read=result.blocked_read,
                outside_path_suspects=result.outside_path_suspects,
                unaudited_commands=result.unaudited_commands,
                unaudited_count=len(result.unaudited_commands),
                exit=result.exit_code,
                wall_seconds=end - start,
                started_at_seconds=None if interval is None else interval[0] - self.started,
                ended_at_seconds=None if interval is None else interval[1] - self.started,
                events_file=result.events_file,
                answer_source=result.answer_source,
                observed_route_source=route_source,
                **{
                    f"observed_{key}": result.observed.get(key)
                    for key in ("model", "effort", "tier")
                },
            )
            with self._lock:
                _log_record(self.logs / "driver-log.jsonl", record)

    def _check_interrupted(self) -> None:
        if self._interrupted:
            raise RuntimeError("Codex call interrupted")

    @contextmanager
    def _start_process(
        self,
        started: Event,
        result: Telemetry,
        argv: list[str],
        streams: tuple[BinaryIO, BinaryIO],
        env: dict[str, str],
        # Optional cwd for callers whose CLI cannot set its own working directory.
        **process_paths: Path | None,
    ) -> Iterator[Callable[[bytes], int]]:
        if extra := set(process_paths) - {"cwd"}:
            raise TypeError(f"unexpected kwargs: {sorted(extra)}")
        stdout, stderr = streams
        with self._lock:
            self._check_interrupted()
            started_at = time.monotonic()
            # A descendant can inherit these log files without delaying our wait for Codex.
            child = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=stdout,
                stderr=stderr,
                env=env,
                cwd=process_paths.get("cwd"),
                start_new_session=True,  # its own group, so a kill reaches its descendants
            )
            self._children.add(child)
            started.set()
        try:
            with child:
                try:
                    yield partial(self._send_and_wait, child)
                finally:
                    with self._lock:
                        if child.returncode is None:
                            # A timeout, failure or interrupt kills the whole tree (the interrupt
                            # handler also kills each child's own group, never the driver's).
                            _kill_group(child)
                            child.kill()
                        # The context's final wait may now reap without a competing kill.
                        self._children.remove(child)
        finally:
            result.process_interval = (started_at, time.monotonic())

    def _send_and_wait(self, child: subprocess.Popen[bytes], prompt: bytes) -> int:
        deadline = time.monotonic() + self.route.timeout
        stdin = child.stdin
        if stdin is None:
            raise RuntimeError("Codex stdin pipe unavailable")
        # The fixed prompts fit in one pipe write. As in communicate, a child can exit early.
        try:
            with stdin:
                stdin.write(prompt)
        except BrokenPipeError:
            pass
        while True:
            # Serialize reaping and recording the return code with the interrupt's kill.
            with self._lock:
                returncode = child.poll()
            if returncode is not None:
                return returncode
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(child.args, self.route.timeout)
            time.sleep(min(0.05, remaining))

    def _interrupt(self) -> None:
        with self._lock:
            for child in self._children:
                if child.returncode is None:
                    try:
                        _kill_group(child)  # its own session: reaches its tests and shells too
                    except OSError as error:
                        _warn_stderr(f"host Codex driver: group kill failed: {error}")
                    try:
                        child.kill()
                    except OSError as error:
                        _warn_stderr(f"host Codex driver: child kill failed: {error}")

    def _stop_batch(self, futures: Sequence[Future[None]]) -> None:
        # Also close the gates when cleanup starts from a non-signal exception.
        self._interrupted = True
        try:
            while True:
                try:
                    self._interrupt()
                    break
                except KeyboardInterrupt:
                    continue
        finally:
            while True:
                try:
                    _wait_batch(futures)
                    break
                except KeyboardInterrupt:
                    continue

    def _reserve(self, count: int, limit: int | None = None) -> tuple[int, int]:
        with self._lock:
            self._check_interrupted()
            if limit is not None:
                self._call_limit = limit
            reserved = min(count, max(0, self._call_limit - self.calls))
            self.calls += reserved
            return reserved, self._call_limit

    def answer(self, request: Request, limit: int, started: Event, *, batch: int) -> None:
        try:
            self.call(request, retry=False, batch=batch, started=started)
        except TruncatedRead:
            reserved, _ = self._reserve(1, limit)
            if not reserved:
                raise ValueError(f"max calls ({limit}) reached") from None
            self.call(request, retry=True, batch=batch, started=started)
        finally:
            started.set()  # A call can fail while preparing its bundle or starting Codex.

    def answer_batch(self, requests: Sequence[Request], limit: int, batch: int) -> bool:
        reserved, _ = self._reserve(len(requests), limit)
        workers = ThreadPoolExecutor(max_workers=MAX_BLOCKS)
        futures: list[Future[None]] = []
        starts: list[Event] = []

        def answer_if_registered(request: Request, started: Event) -> None:
            # An interrupt inside submit can enqueue work before returning its future.
            with self._lock:
                registered = started in starts
            if registered:
                self.answer(request, limit, started, batch=batch)

        completed = False
        try:
            self._deferring_interrupt = True
            try:
                for request in requests[:reserved]:
                    started = Event()
                    with self._lock:
                        futures.append(workers.submit(answer_if_registered, request, started))
                        starts.append(started)
                    if self._interrupted:
                        break
                # Timed startup waits let the main thread check the gate outside the Event lock.
                for started in starts:
                    while not self._interrupted and not started.wait(WAIT_POLL_SECONDS):
                        pass
            finally:
                self._deferring_interrupt = False
            if self._interrupted:
                raise KeyboardInterrupt
            _wait_batch(futures)
            completed = True
        finally:
            try:
                while not completed:
                    try:
                        self._stop_batch(futures)
                        break
                    except KeyboardInterrupt:
                        # A signal that lands at _stop_batch entry, before it closes the gate,
                        # is retried here.
                        continue
            finally:
                workers.shutdown(wait=False)

        errors = [future.exception(timeout=0) for future in futures]
        errors.extend(ValueError(f"max calls ({limit}) reached") for _ in requests[reserved:])
        for request, error in zip(requests, errors, strict=True):
            if error is not None:
                print(f"host Codex driver: {request.module}: {_call_error(error)}", file=sys.stderr)
        return any(error is not None for error in errors)


def _call_error(error: BaseException) -> str:
    message = " ".join(str(error).splitlines())
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


# The C6 wait seam takes only futures. Bind the signal gate to the current driver context.
_SIGNAL_DRIVER: ContextVar[Driver | None] = ContextVar("_SIGNAL_DRIVER", default=None)


def _wait_batch(futures: Sequence[Future[None]]) -> None:
    state = _SIGNAL_DRIVER.get()
    if state is not None and state._interrupted:
        state = None  # The cleanup wait drains after the gate has already closed.
    if state is not None:
        state._deferring_interrupt = True
    try:
        while not all(future.done() for future in futures):
            if state is not None and state._interrupted:
                raise KeyboardInterrupt
            time.sleep(WAIT_POLL_SECONDS)
    finally:
        if state is not None:
            state._deferring_interrupt = False
    if state is not None and state._interrupted:
        raise KeyboardInterrupt


def _launcher_options(command: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--context")  # Disambiguate abbreviations of --config.
    parser.add_argument("--config", action="append")
    parser.add_argument("--modules", nargs="+", default=[])
    # The launcher keeps only its last --modules; a repeated approved list is read in full.
    parser.add_argument("--approved-preset-modules", nargs="+", action="extend", default=[])
    parser.add_argument("--out")
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--prior", action="append", default=[])
    options, _ = parser.parse_known_args(command)
    if options.config != ["host"] or options.live:
        raise ValueError("the driver requires a --config host launcher and refuses --live")
    named = (*options.modules, *options.approved_preset_modules)
    if "CP-8" in named or any(prior != "none" for prior in options.prior):
        raise ValueError(CP8_REFUSAL)
    return options


def _restore_scope(directory: Path) -> Path:
    scope = Path(__file__).resolve().parents[1] / SCOPE_FILE
    raw = scope.read_text(encoding="utf-8")
    cut_line = re.compile(r"^(Register scope in this transport: )do not write\b", re.MULTILINE)
    text = re.sub(
        cut_line.pattern + r"[^\n]+?(?=\. Any figure)",
        r"\1no register is cut",
        raw,
        flags=cut_line.flags,
    )
    if cut_line.search(text):
        raise ValueError(f"register cuts remain in generated {scope.name}")
    directory.mkdir(parents=True, exist_ok=True)
    local = directory / scope.name
    try:
        with local.open("x", encoding="utf-8") as stream:
            stream.write(text)
    except FileExistsError:
        if local.is_symlink() or local.read_text(encoding="utf-8") != text:
            raise ValueError(f"run-local scope changed: {local}") from None
    return local


def _separate_logs(logs: Path, directory: Path) -> None:
    if logs.is_relative_to(directory):
        raise ValueError(f"--log-dir must be outside the run folder: {directory}")


def _validate_manifest_tasks(
    modules: Sequence[str], record: dict[str, object]
) -> dict[str, object]:
    tasks = record.get("instructions")
    if not isinstance(tasks, dict):
        raise TypeError("launcher manifest has no instructions object")
    hybrid = record.get("cp5_hybrid", False)
    if not isinstance(hybrid, bool):
        raise TypeError("launcher manifest has an invalid cp5_hybrid flag")
    mode = record.get("cp5_hybrid_mode")
    if mode is not None and (not hybrid or mode not in ("layer", "per_module")):
        raise ValueError("launcher manifest has an invalid cp5_hybrid_mode")
    expected = (
        registry.hybrid_order(modules, mode="layer" if mode == "layer" else "per_module")
        if hybrid
        else modules
    )
    if any(map(registry.is_audit_id, modules)) or set(tasks) != set(expected):
        raise ValueError("launcher manifest instructions differ from the Modules: line")
    return tasks


def _waiting_modules(lines: Sequence[str]) -> list[str]:
    modules = _one(lines, "Modules:").split(", ")
    if "CP-8" in modules:
        raise ValueError(CP8_REFUSAL)
    if not all(MODULE.fullmatch(module) for module in modules):
        raise ValueError("invalid launcher Modules: line")
    return modules


@contextmanager
def _driver_signals(driver: Driver) -> Iterator[None]:
    if current_thread() is not main_thread():
        yield
        return

    received = False
    restoring = False

    def interrupt(_signum: int, _frame: FrameType | None) -> None:
        nonlocal received
        # One statement reads and closes the gate (C8); nothing before it can be interrupted.
        cleanup_started, driver._interrupted = driver._interrupted, True
        received = True
        # Batch waits raise after releasing library locks. Later signals join cleanup.
        if not (cleanup_started or restoring or driver._deferring_interrupt):
            raise KeyboardInterrupt

    previous_int = signal.getsignal(signal.SIGINT)
    previous_term = signal.getsignal(signal.SIGTERM)
    previous_driver = _SIGNAL_DRIVER.get()
    try:
        _SIGNAL_DRIVER.set(driver)
        signal.signal(signal.SIGINT, interrupt)
        signal.signal(signal.SIGTERM, interrupt)
        yield
    finally:
        restoring = True
        _SIGNAL_DRIVER.set(previous_driver)
        sigint_restored = False
        while True:
            try:
                if not sigint_restored:
                    signal.signal(signal.SIGINT, previous_int)
                    sigint_restored = True
                signal.signal(signal.SIGTERM, previous_term)
                break
            except KeyboardInterrupt:
                # ponytail: without masking signals, another SIGINT in this retry handler can
                # escape before the SIGTERM restore completes.
                received = True
        if received:
            raise KeyboardInterrupt  # A recorded signal ends the drive as an interrupt (exit 130).


def _drive(args: argparse.Namespace) -> int:
    command = args.launcher[1:]
    if args.launcher[:1] != ["--"] or not command:
        raise ValueError("give the launcher command after --")
    options = _launcher_options(command)
    logs = args.log_dir.resolve()
    route = CodexRoute(args.model, args.effort, args.tier, args.call_timeout)
    sources_folder = options.sources.expanduser().resolve() if options.sources else None
    driver = Driver(
        route, logs, _pinned_paths(args.pinned), writer=args.writer, sources_folder=sources_folder
    )
    run_directory = Path(options.out).expanduser().resolve() if options.out else None
    if run_directory is not None:
        _separate_logs(logs, run_directory)
    if args.restore_all_registers:
        if run_directory is None:
            raise ValueError("--restore-all-registers requires an explicit launcher --out")
        scope = _restore_scope(run_directory)
        command.extend(["--register-scope", str(scope)])
    try:
        with _driver_signals(driver):
            return _launch_batches(driver, command, run_directory, args.max_calls)
    except KeyboardInterrupt:
        print("host Codex driver: interrupted", file=sys.stderr)
        return 130


def _launch_batches(
    driver: Driver, command: list[str], run_directory: Path | None, limit: int | None
) -> int:
    batch = 0
    while True:
        batch += 1
        launch = _run_untracked(command)
        print(launch.stderr, end="", file=sys.stderr)
        terminal = launch.returncode != 3
        if terminal:
            print(launch.stdout, end="", flush=True)
        lines = launch.stdout.splitlines()
        driver.log_launch(batch, launch.returncode, lines, run_directory=run_directory)
        if terminal:
            return launch.returncode
        modules = _waiting_modules(lines)
        manifest = _absolute(_one(lines, "Manifest:"))
        directory = manifest.parent.resolve()
        if run_directory is not None and directory != run_directory:
            raise ValueError(f"Manifest folder differs from --out: {directory} != {run_directory}")
        tasks = _validate_manifest_tasks(modules, _read_record(manifest, "Launcher manifest"))
        requests = _requests(lines, directory)
        if any(request.module not in tasks for request in requests):
            raise ValueError("launcher answer request names a task outside the manifest")
        if limit is None:
            limit = len(tasks) * 3
        if driver.answer_batch(requests, limit, batch):
            return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--pinned", type=Path)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--effort", choices=("medium", "high"), default="medium")
    parser.add_argument("--tier", choices=("default", "fast", "ultrafast"), default="ultrafast")
    parser.add_argument("--writer")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--call-timeout", type=float, default=45 * 60)
    parser.add_argument("--restore-all-registers", action="store_true")
    parser.add_argument("--check-events", type=Path)
    parser.add_argument("--bundle-root", type=Path)
    parser.add_argument("launcher", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.check_events:
            if args.bundle_root is None or args.launcher:
                parser.error("--check-events requires --bundle-root and no launcher command")
            return _check_saved_events(args.check_events, args.bundle_root.resolve())
        if args.pinned is None or args.log_dir is None:
            parser.error("--pinned and --log-dir are required in run mode")
        if args.max_calls is not None and args.max_calls < 1:
            parser.error("--max-calls must be positive")
        if not math.isfinite(args.call_timeout) or args.call_timeout <= 0:
            parser.error("--call-timeout must be finite and positive")
        return _drive(args)
    except (OSError, TypeError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"host Codex driver: {error}", file=sys.stderr)
        return 2


def _check_saved_events(events: Path, bundle: Path) -> int:
    result = Telemetry()
    _scan_events(events, bundle, result)
    report = {
        key: value
        for key, value in (
            ("blocked_read", result.blocked_read),
            ("unaudited_commands", result.unaudited_commands),
            ("outside_path_suspects", result.outside_path_suspects),
        )
        if value
    }
    if report:
        print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
