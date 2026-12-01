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
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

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

_VALID_CODES = frozenset({"pdf_unreadable", "pdf_timeout", "pdf_memory_limit"})
_ENV_PASSTHROUGH = ("PATH", "PYTHONPATH", "VIRTUAL_ENV", "SYSTEMROOT")
_NO_OUTPUT_REASON = "pdf_unreadable: PDF extractor produced no valid output"


@dataclass(frozen=True)
class PdfExtractResult:
    """Extracted text and metadata from a validated PDF."""

    text: str
    page_count: int
    truncated: bool


@dataclass(frozen=True)
class PdfExtractRefused:
    """A refused or failed PDF extraction; never echoes raw PDF content or stderr."""

    code: str
    reason: str


PdfExtractOutcome = PdfExtractResult | PdfExtractRefused


def _safe_subprocess_env() -> dict[str, str]:
    """Minimal environment for the isolated PDF child: never passes secrets or user-agent."""
    env: dict[str, str] = {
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
        return _parse_success(data, max_pages, max_chars)
    if data.get("ok") is False:
        code = data.get("code")
        if isinstance(code, str) and code in _VALID_CODES:
            return PdfExtractRefused(code, _sanitise_reason(code, data.get("reason")))
    return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)


def _cpu_limited(returncode: int, sigxcpu: int | None) -> bool:
    if _WINDOWS:
        return returncode == pdf_windows.CPU_LIMIT_EXIT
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
    if problem := _pre_spawn_problem(body, max_bytes):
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
            str(max_pages),
            "--max-chars",
            str(max_chars),
            "--memory-bytes",
            str(memory_limit_bytes),
        ]
        try:
            done = subprocess.run(
                argv,
                cwd=tmp_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout_s,
                env=_safe_subprocess_env(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return PdfExtractRefused(
                "pdf_timeout", f"pdf_timeout: PDF extraction timed out after {timeout_s:g}s"
            )
        except OSError:
            return PdfExtractRefused("pdf_unreadable", _NO_OUTPUT_REASON)
        return _map_result(done.returncode, out_path, max_pages, max_chars)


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


def _write_error(out_path: Path, code: str, reason: str) -> int:
    payload = {"ok": False, "code": code, "reason": reason}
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
    import struct
    import zlib

    import pypdf
    import pypdf.errors

    _check_rss(memory_limit_bytes)
    try:
        reader = pypdf.PdfReader(str(in_path), strict=False)
        _check_rss(memory_limit_bytes)
        if reader.is_encrypted:
            return _write_error(
                out_path, "pdf_unreadable", "pdf_unreadable: encrypted PDF is not supported"
            )
        page_count = len(reader.pages)
        if page_count == 0:
            return _write_error(out_path, "pdf_unreadable", "pdf_unreadable: PDF contains no pages")
        if page_count > max_pages:
            return _write_error(
                out_path,
                "pdf_unreadable",
                f"pdf_unreadable: PDF has {page_count} pages, exceeding {max_pages}-page cap",
            )
        joined, truncated = _extract_pages(reader.pages, max_chars, memory_limit_bytes)
    except (
        pypdf.errors.PyPdfError,
        OSError,
        EOFError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        ArithmeticError,
        LookupError,
        UnicodeError,
        RecursionError,
        RuntimeError,
        struct.error,
        zlib.error,
    ):
        # Fail closed on any pypdf parsing or stream error without echoing untrusted PDF bytes.
        return _write_error(out_path, "pdf_unreadable", "pdf_unreadable: could not parse PDF")
    if not joined.strip():
        return _write_error(
            out_path, "pdf_unreadable", "pdf_unreadable: PDF contains no extractable text"
        )
    payload = {
        "ok": True,
        "text": joined,
        "page_count": page_count,
        "truncated": truncated,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return 0


def _worker_main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated PDF text extraction worker.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-pages", required=True, type=int)
    parser.add_argument("--max-chars", required=True, type=int)
    parser.add_argument("--memory-bytes", required=True, type=int)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if _WINDOWS:
        try:
            pdf_windows.apply_job_limits(SUBPROCESS_CPU_LIMIT_S, args.memory_bytes)
        except (OSError, ValueError):
            return _write_error(
                args.output, "pdf_unreadable", "pdf_unreadable: Windows PDF limits unavailable"
            )
    else:
        _apply_posix_limits(args.memory_bytes)
    try:
        return _extract_with_pypdf(
            args.input, args.output, args.max_pages, args.max_chars, args.memory_bytes
        )
    except MemoryError:
        return EXIT_MEMORY_LIMIT


if __name__ == "__main__":
    raise SystemExit(_worker_main())
