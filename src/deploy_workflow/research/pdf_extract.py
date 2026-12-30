"""Isolated, resource-bounded subprocess PDF text extractor.

``pypdf`` is imported ONLY inside the child worker entry point (``_worker_main``) invoked via
``python -m deploy_workflow.research.pdf_extract``, never at module import time and never in the
parent process.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Protocol, cast

from . import pdf_windows

MAX_PDF_BYTES = 5_000_000
MAX_PDF_PAGES = 150
MAX_TEXT_CHARS = 2_000_000
EXTRACT_TIMEOUT_S = 15.0
SUBPROCESS_CPU_LIMIT_S = 14
SUBPROCESS_MEMORY_BYTES = 512 * 1024 * 1024
SUBPROCESS_FSIZE_BYTES = 16 * 1024 * 1024
MAX_OUTPUT_BYTES = 16 * 1024 * 1024
EXIT_MEMORY_LIMIT = 42
_WINDOWS = sys.platform == "win32"

_ENV_PASSTHROUGH = ("PATH", "PYTHONPATH", "VIRTUAL_ENV", "SYSTEMROOT")
_NO_OUTPUT_REASON = "pdf_unreadable: PDF extractor produced no valid output"


@dataclass(frozen=True)
class PdfExtractResult:
    """Extracted text and metadata from a validated PDF."""

    text: str
    page_count: int
    truncated: bool


type _PageStatus = Literal["ok", "unreadable", "error"]


@dataclass(frozen=True)
class PdfPageEntry:
    page_number: int
    text: str
    status: _PageStatus


@dataclass(frozen=True)
class PdfPagesResult:
    pages: tuple[PdfPageEntry, ...]
    page_count: int
    truncated: bool


@dataclass(frozen=True)
class PdfExtractRefused:
    """A refused or failed PDF extraction; never echoes raw PDF content or stderr."""

    code: str
    reason: str


PdfExtractOutcome = PdfExtractResult | PdfExtractRefused


@dataclass(frozen=True)
class _PdfLimits:
    timeout_s: float = EXTRACT_TIMEOUT_S
    max_bytes: int = MAX_PDF_BYTES
    max_pages: int = MAX_PDF_PAGES
    max_chars: int = MAX_TEXT_CHARS
    memory_bytes: int = SUBPROCESS_MEMORY_BYTES


def _safe_subprocess_env() -> dict[str, str]:
    """Minimal environment for the isolated PDF child: never passes secrets or user-agent."""
    env: dict[str, str] = {
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONSAFEPATH": "1",
        "PYTHONUTF8": "1",
    }
    for key in _ENV_PASSTHROUGH:
        value = os.environ.get(key)
        if value is not None:
            env[key] = value
    return env


def _sanitise_reason(code: str, raw: object) -> str:
    fallback = f"{code}: PDF extraction failed"
    if not isinstance(raw, str):
        return fallback
    chars: list[str] = []
    need_space = False
    for ch in raw:
        if "!" <= ch <= "~":
            if need_space and chars:
                chars.append(" ")
            chars.append(ch)
            need_space = False
            # 201 collapsed chars suffice to preserve chevron breaks at indices <= 199.
            if len(chars) >= 201:
                break
        elif ch == " ":
            need_space = True
    cleaned = "".join(chars)
    if not cleaned.startswith(f"{code}: "):
        return fallback
    while "<<<" in cleaned:
        cleaned = cleaned.replace("<<<", "<< <")
    while ">>>" in cleaned:
        cleaned = cleaned.replace(">>>", "> >>")
    return cleaned[:200]


def _parse_success(data: dict[object, object], max_pages: int, max_chars: int) -> PdfExtractOutcome:
    text = data.get("text")
    page_count = data.get("page_count")
    truncated = data.get("truncated", False)
    if (
        max_chars <= 0
        or not isinstance(text, str)
        or not isinstance(page_count, int)
        or isinstance(page_count, bool)
        or not (0 < page_count <= max_pages)
        or not isinstance(truncated, bool)
    ):
        return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)
    if len(text) > max_chars:
        text = text[:max_chars]
        truncated = True
    if not text or text.isspace():
        return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)
    return PdfExtractResult(text=text, page_count=page_count, truncated=truncated)


def _read_output_json(out_path: Path) -> dict[object, object] | None:
    try:
        if not out_path.is_file() or out_path.stat().st_size > MAX_OUTPUT_BYTES:
            return None
        parsed = json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _map_result(
    returncode: int, out_path: Path, max_pages: int, max_chars: int
) -> PdfExtractOutcome:
    data = _worker_success(returncode, out_path)
    return _parse_success(data, max_pages, max_chars) if isinstance(data, dict) else data


def _worker_success(returncode: int, out_path: Path) -> dict[object, object] | PdfExtractRefused:
    sigkill = getattr(signal, "SIGKILL", 9)
    if returncode in (EXIT_MEMORY_LIMIT, -sigkill, 128 + sigkill):
        return PdfExtractRefused(
            "pdf_memory_limit", "pdf_memory_limit: PDF extractor exceeded memory limit"
        )
    sigxcpu = getattr(signal, "SIGXCPU", None)
    if _cpu_limited(returncode, sigxcpu):
        return PdfExtractRefused("pdf_timeout", "pdf_timeout: PDF extractor exceeded CPU limit")
    data = _read_output_json(out_path)
    if data is None:
        return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)
    if returncode == 0 and data.get("ok") is True:
        return data
    if data.get("ok") is False:
        code = data.get("code")
        if code == "pdf_unreadable":
            return PdfExtractRefused(code, _sanitise_reason(code, data.get("reason")))
    return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)


def _parse_page_entry(entry: object, number: int) -> PdfPageEntry | None:
    if not isinstance(entry, dict):
        return None
    page_number, text, status = entry.get("page_number"), entry.get("text"), entry.get("status")
    if type(page_number) is not int or page_number != number or not isinstance(text, str):
        return None
    if status not in ("ok", "unreadable", "error") or bool(text) != (status == "ok"):
        return None
    return PdfPageEntry(number, text, cast(_PageStatus, status))


def _map_pages_result(
    returncode: int, out_path: Path, max_pages: int, max_chars: int
) -> PdfPagesResult | PdfExtractRefused:
    data = _worker_success(returncode, out_path)
    if isinstance(data, PdfExtractRefused):
        return data
    raw_pages = data.get("pages")
    page_count = data.get("page_count")
    truncated = data.get("truncated")
    invalid = PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)
    if (
        not isinstance(raw_pages, list)
        or type(page_count) is not int
        or not 0 < len(raw_pages) <= min(page_count, max_pages)
        or not isinstance(truncated, bool)
        or (not truncated and len(raw_pages) != page_count)
        or max_chars <= 0
    ):
        return invalid
    pages = []
    for number, entry in enumerate(raw_pages, 1):
        page = _parse_page_entry(entry, number)
        if page is None:
            return invalid
        pages.append(page)
    if sum(len(page.text) for page in pages) > max_chars:
        return invalid
    return PdfPagesResult(tuple(pages), page_count, truncated)


def _cpu_limited(returncode: int, sigxcpu: int | None) -> bool:
    if _WINDOWS:
        return returncode in pdf_windows.CPU_LIMIT_EXITS
    return sigxcpu is not None and returncode in (-sigxcpu, 128 + sigxcpu)


def _pre_spawn_problem(body: bytes, max_bytes: int) -> PdfExtractRefused | None:
    if len(body) == 0:
        return PdfExtractRefused("pdf_unreadable", "pdf_unreadable: PDF body is empty")
    if len(body) > max_bytes:
        return PdfExtractRefused(
            "pdf_unreadable", f"pdf_unreadable: PDF size {len(body)} exceeds {max_bytes}-byte cap"
        )
    if b"%PDF-" not in body[:1024]:
        return PdfExtractRefused("pdf_unreadable", "pdf_unreadable: missing PDF header")
    return None


def extract_pdf_text(  # noqa: PLR0913 - keyword options specified by contract
    body: bytes,
    *,
    timeout_s: float = EXTRACT_TIMEOUT_S,
    max_bytes: int = MAX_PDF_BYTES,
    max_pages: int = MAX_PDF_PAGES,
    max_chars: int = MAX_TEXT_CHARS,
    memory_limit_bytes: int = SUBPROCESS_MEMORY_BYTES,
    command: Sequence[str] | None = None,
) -> PdfExtractOutcome:
    """Extract text from ``body`` in an isolated, resource-bounded subprocess."""
    limits = _PdfLimits(timeout_s, max_bytes, max_pages, max_chars, memory_limit_bytes)
    return _run_pdf_worker(body, limits, command, _map_result)


def extract_pdf_pages(
    raw: bytes,
    *,
    timeout_s: float = EXTRACT_TIMEOUT_S,
    max_bytes: int = MAX_PDF_BYTES,
    max_pages: int = MAX_PDF_PAGES,
    max_chars: int = MAX_TEXT_CHARS,
) -> PdfPagesResult | PdfExtractRefused:
    """Keep page numbers and extraction status, including for unreadable pages."""
    limits = _PdfLimits(timeout_s, max_bytes, max_pages, max_chars)
    return _run_pdf_worker(raw, limits, None, _map_pages_result, preserve_pages=True)


def _run_pdf_worker[T](
    body: bytes,
    limits: _PdfLimits,
    command: Sequence[str] | None,
    map_result: Callable[[int, Path, int, int], T],
    *,
    preserve_pages: bool = False,
) -> T | PdfExtractRefused:
    if problem := _pre_spawn_problem(body, limits.max_bytes):
        return problem
    base_cmd = (
        list(command)
        if command is not None
        else [sys.executable, "-m", "deploy_workflow.research.pdf_extract"]
    )
    with tempfile.TemporaryDirectory(prefix="cpos-pdf-") as tmp_dir:
        tmp = Path(tmp_dir)
        in_path = tmp / "in.pdf"
        out_path = tmp / "out.json"
        in_path.write_bytes(body)
        argv = [
            *base_cmd,
            "--input",
            str(in_path),
            "--output",
            str(out_path),
            "--max-pages",
            str(limits.max_pages),
            "--max-chars",
            str(limits.max_chars),
            "--memory-bytes",
            str(limits.memory_bytes),
        ]
        if preserve_pages:
            argv.append("--preserve-pages")
        try:
            done = subprocess.run(
                argv,
                cwd=tmp_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=limits.timeout_s,
                env=_safe_subprocess_env(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return PdfExtractRefused(
                "pdf_timeout", f"pdf_timeout: PDF extraction timed out after {limits.timeout_s:g}s"
            )
        except OSError:
            return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)
        return map_result(done.returncode, out_path, limits.max_pages, limits.max_chars)


# ---- isolated child worker (never imported or run in parent) ----------------------------------


def _set_rlimit(res: int, limit: int) -> None:
    if os.name != "posix":
        return
    import resource

    try:
        _soft, hard = resource.getrlimit(res)
        bound = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
        resource.setrlimit(res, (bound, bound))
    except (ValueError, OSError):
        # macOS XNU rejects RLIMIT_AS below the dyld shared cache; RSS polling still enforces cap.
        return


def _apply_posix_limits(memory_limit_bytes: int) -> None:
    if os.name != "posix":
        return
    import resource

    _set_rlimit(resource.RLIMIT_CPU, SUBPROCESS_CPU_LIMIT_S)
    _set_rlimit(resource.RLIMIT_FSIZE, SUBPROCESS_FSIZE_BYTES)
    _set_rlimit(resource.RLIMIT_AS, memory_limit_bytes)


def _linux_vm_hwm_bytes(status_path: Path = Path("/proc/self/status")) -> int | None:
    """Return Linux post-execve peak RSS (``VmHWM``) in bytes, or ``None`` if unavailable."""
    try:
        text = status_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        # Caller falls back to getrusage(RUSAGE_SELF), which still enforces the memory cap.
        return None
    for line in text.splitlines():
        if not line.startswith("VmHWM:"):
            continue
        parts = line.split(":", 1)[1].split()
        if len(parts) == 2 and parts[0].isascii() and parts[0].isdigit() and parts[1] == "kB":
            return int(parts[0]) * 1024
        return None
    return None


def _check_rss(memory_limit_bytes: int) -> None:
    if os.name != "posix":
        return
    rss_bytes: int | None = None
    if sys.platform.startswith("linux"):
        rss_bytes = _linux_vm_hwm_bytes()
    if rss_bytes is None:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_bytes = rss if sys.platform == "darwin" else rss * 1024
    if rss_bytes > memory_limit_bytes:
        sys.exit(EXIT_MEMORY_LIMIT)


def _write_error(out_path: Path, reason: str) -> int:
    payload = {"ok": False, "code": "pdf_unreadable", "reason": reason}
    out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return 1


class _PageLike(Protocol):
    def extract_text(self) -> str: ...


def _extract_pages(
    pages: Sequence[_PageLike], max_chars: int, memory_limit_bytes: int
) -> tuple[str, bool]:
    parts: list[str] = []
    total_chars = 0
    truncated = False
    for page in pages:
        chunk = page.extract_text() or ""
        _check_rss(memory_limit_bytes)
        if not chunk:
            continue
        sep = 2 if parts else 0
        remaining = max_chars - total_chars - sep
        if remaining <= 0:
            truncated = True
            break
        if len(chunk) > remaining:
            parts.append(chunk[:remaining])
            truncated = True
            break
        parts.append(chunk)
        total_chars += sep + len(chunk)
    return "\n\n".join(parts), truncated


def _extract_with_pypdf(
    in_path: Path, out_path: Path, max_pages: int, max_chars: int, memory_limit_bytes: int
) -> int:
    limits = _PdfLimits(max_pages=max_pages, max_chars=max_chars, memory_bytes=memory_limit_bytes)
    return _write_pdf_extract(in_path, out_path, limits)


def _numbered_pages(
    pages: Sequence[_PageLike],
    page_count: int,
    limits: _PdfLimits,
    errors: tuple[type[Exception], ...],
) -> dict[str, object]:
    entries: list[PdfPageEntry] = []
    remaining = limits.max_chars
    truncated = page_count > limits.max_pages
    for number in range(1, min(page_count, limits.max_pages) + 1):
        try:
            text = (pages[number - 1].extract_text() or "").strip()
        except errors:
            entry = PdfPageEntry(number, "", "error")
        else:
            entry = PdfPageEntry(number, text, "ok" if text else "unreadable")
        _check_rss(limits.memory_bytes)
        if len(entry.text) > remaining:
            if remaining > 0:
                entries.append(PdfPageEntry(number, entry.text[:remaining], entry.status))
            truncated = True
            break
        entries.append(entry)
        remaining -= len(entry.text)
    return {
        "pages": [asdict(entry) for entry in entries],
        "page_count": page_count,
        "truncated": truncated,
    }


def _write_pdf_extract(
    in_path: Path, out_path: Path, limits: _PdfLimits, *, preserve_pages: bool = False
) -> int:
    import struct
    import zlib

    import pypdf
    import pypdf.errors

    parse_errors = (
        pypdf.errors.PyPdfError,
        OSError,
        EOFError,
        ValueError,
        TypeError,
        AttributeError,
        ArithmeticError,
        LookupError,
        RuntimeError,
        struct.error,
        zlib.error,
    )
    _check_rss(limits.memory_bytes)
    try:
        # Avoid deploy_vii.pdf_text.pypdf_reader_context to preserve parent lazy-import isolation.
        with pypdf.apply_configuration(disable_legacy_handling=True):
            reader = pypdf.PdfReader(str(in_path), strict=False)
        _check_rss(limits.memory_bytes)
        if reader.is_encrypted:
            return _write_error(out_path, "pdf_unreadable: encrypted PDF is not supported")
        page_count = len(reader.pages)
        if page_count == 0:
            return _write_error(out_path, "pdf_unreadable: PDF contains no pages")
        if preserve_pages:
            payload = _numbered_pages(reader.pages, page_count, limits, parse_errors)
        elif page_count > limits.max_pages:
            return _write_error(
                out_path,
                f"pdf_unreadable: PDF has {page_count} pages, "
                f"exceeding {limits.max_pages}-page cap",
            )
        else:
            joined, truncated = _extract_pages(reader.pages, limits.max_chars, limits.memory_bytes)
            if not joined.strip():
                return _write_error(out_path, "pdf_unreadable: PDF contains no extractable text")
            payload = {"text": joined, "page_count": page_count, "truncated": truncated}
    except parse_errors:
        # Fail closed on any pypdf parsing or stream error without echoing untrusted PDF bytes.
        return _write_error(out_path, "pdf_unreadable: could not parse PDF")
    out_path.write_text(json.dumps({"ok": True, **payload}, ensure_ascii=False), encoding="utf-8")
    return 0


def _worker_main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated PDF text extraction worker.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-pages", required=True, type=int)
    parser.add_argument("--max-chars", required=True, type=int)
    parser.add_argument("--memory-bytes", required=True, type=int)
    parser.add_argument("--preserve-pages", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)
    if _WINDOWS:
        try:
            pdf_windows.apply_job_limits(SUBPROCESS_CPU_LIMIT_S, args.memory_bytes)
        except (OSError, ValueError):
            return _write_error(args.output, "pdf_unreadable: Windows PDF limits unavailable")
    else:
        _apply_posix_limits(args.memory_bytes)
    try:
        if args.preserve_pages:
            limits = _PdfLimits(
                max_pages=args.max_pages, max_chars=args.max_chars, memory_bytes=args.memory_bytes
            )
            return _write_pdf_extract(args.input, args.output, limits, preserve_pages=True)
        return _extract_with_pypdf(
            args.input, args.output, args.max_pages, args.max_chars, args.memory_bytes
        )
    except MemoryError:
        return EXIT_MEMORY_LIMIT


if __name__ == "__main__":
    raise SystemExit(_worker_main())
