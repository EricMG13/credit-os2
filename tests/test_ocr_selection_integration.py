"""Configured OCR readiness, launch admission and failures in both readers."""

import hashlib
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO, Literal
from unittest.mock import patch

import pytest

from deploy_vii import ocr_selection, pdf_text, preparation, second_reading
from deploy_vii.ocr_runtime import OcrReadiness, OcrSettings
from deploy_vii.ocr_selection import check_ocr
from deploy_vii.preparation import PreparedPack, SourceRequest
from deploy_vii.second_reading import Limits
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_pdf_text import _make_pdf, _text_stream
from tests.test_second_reading import _RUN

_REQUEST = SourceRequest(source_id="scan", path="scan.pdf", media_type="application/pdf")


class _Install:
    def __init__(self, root: Path) -> None:
        self.settings = OcrSettings(root / "pdftoppm", root / "tesseract", root)
        self.calls: list[tuple[str, int]] = []
        self.banners = {
            "-v": b"pdftoppm version 25.01.0\n",
            "--version": b"tesseract 5.4.0.20240606\n",
        }
        self.failure: tuple[str, type[Exception]] | None = None

    def run(
        self, args: list[str], *, check: bool, capture_output: bool, timeout: int
    ) -> subprocess.CompletedProcess[bytes]:
        assert check and capture_output
        tool, option = Path(args[0]).name, args[1]
        self.calls.append((tool, timeout))
        if (
            self.failure
            and tool == self.failure[0]
            and (option == "-r" or Path(option).name.startswith("page-"))
        ):
            error = self.failure[1]
            raise error(args, timeout) if error is subprocess.TimeoutExpired else error(args[0])
        if option in self.banners:
            return subprocess.CompletedProcess(args, 0, self.banners[option], b"")
        if tool == "pdftoppm":
            Path(f"{args[-1]}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return subprocess.CompletedProcess(args, 0, b"CREDIT 12345\n", b"")


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Install:
    (tmp_path / "eng.traineddata").write_bytes(b"data")
    found = _Install(tmp_path)
    monkeypatch.setattr(preparation.subprocess, "run", found.run)
    monkeypatch.setattr(preparation.shutil, "which", lambda name: name)
    return found


def _unread(reason: str, pages: int = 2) -> list[dict[str, str]]:
    return [{"locator": f"page:{n}", "reason": reason} for n in range(1, pages + 1)]


def test_missing_selected_pdftoppm_is_recorded_without_path_fallback(tmp_path: Path) -> None:
    (tmp_path / "eng.traineddata").write_bytes(b"data")
    settings = OcrSettings(tmp_path / "missing-pdftoppm", tmp_path / "missing-tesseract", tmp_path)
    reason = "OCR unavailable: pdftoppm missing"
    scan = _make_pdf([b""])
    source = preparation.prepare_source(_REQUEST, scan, settings)
    assert source.status == "unreadable"
    assert reason in (source.limitation or "")
    context = second_reading._ReadContext(Limits(), 10, lambda: 0, settings, check_ocr(settings))
    second = second_reading._read_source(source, scan, context)
    assert reason in second["not_checked"]

    text = _make_pdf([_text_stream("Revenue 1,003.0 in 2025")])
    source = preparation.prepare_source(_REQUEST, text, settings)
    assert source.status == "ready"
    second = second_reading._read_source(source, text, context)
    assert second["not_read"] == _unread(reason, pages=1)


@pytest.mark.parametrize(
    "case",
    [
        ("eng", b"data", ("probe_failed", "pdftoppm")),
        ("deu", b"data", ("unconfigured", "language_data")),
        ("eng", b"", ("probe_failed", "language_data")),
    ],
)
def test_invalid_readiness_inputs(
    install: _Install, tmp_path: Path, case: tuple[str, bytes, tuple[str, str]]
) -> None:
    language, data, expected = case
    (tmp_path / f"{language}.traineddata").write_bytes(data)
    install.banners["-v"] = b"-v\n"
    result = check_ocr(replace(install.settings, language=language))
    assert (result.state, result.component) == expected
    assert install.calls == ([("pdftoppm", 30)] if expected[1] == "pdftoppm" else [])


def test_unread_scan_and_mixed_page_notes_reach_consumers(tmp_path: Path) -> None:
    settings = OcrSettings(tmp_path / "pdf", tmp_path / "tess", tmp_path)
    unavailable = OcrReadiness(state="missing", component="tesseract")
    with patch.object(preparation, "check_ocr", return_value=unavailable):
        scan = _make_pdf([b""])
        pages = preparation.ocr_pdf_pages(scan, [""], settings)
        assert pages == [""]
        assert preparation.last_ocr_had_failure()
        mixed = _make_pdf([_text_stream("Revenue 100"), b""])
        pages = preparation.ocr_pdf_pages(mixed, ["Revenue 100", ""], settings)
    assert "OCR unavailable: tesseract missing" in pages[1]
    rows = cpos_launch._page_rows(pages)
    pinned = tmp_path / "source-text" / "report.pdf"
    pinned.parent.mkdir()
    pinned.write_bytes(rows)
    digest = hashlib.sha256(rows).hexdigest()
    assert cpos_launch._read_pinned_source_text(tmp_path, pinned.name, digest) is None
    with (
        patch.dict(handoff._PAGE_TEXT, clear=True),
        patch.object(handoff, "_read_pages", return_value=pages),
    ):
        assert handoff.pages_with_status("report.pdf", mixed)[1]
        assert handoff.pages_with_status("report.pdf", mixed)[1]


def test_launch_refuses_an_unread_scan(tmp_path: Path) -> None:
    scan = tmp_path / "scan.pdf"
    scan.write_bytes(_make_pdf([b""]))
    settings = OcrSettings(tmp_path / "pdf", tmp_path / "tess", tmp_path)

    def read_pages(_key: str, raw: bytes, _is_html: bool) -> list[str]:
        return preparation.ocr_pdf_pages(raw, pdf_text.extract_pdf_pages(raw), settings)

    with pytest.raises(cpos_launch.SourceReadRefused, match="has no extractable text"):
        cpos_launch._pin_one_issuer_file(
            scan, scan.name, host=False, origins={}, read_pages=read_pages
        )


@pytest.mark.parametrize("tool", ["pdftoppm", "tesseract"])
@pytest.mark.parametrize("error", [subprocess.TimeoutExpired, FileNotFoundError, PermissionError])
def test_late_failure_names_tool(
    install: _Install, caplog: pytest.LogCaptureFixture, tool: str, error: type[Exception]
) -> None:
    install.failure = (tool, error)
    raw = _make_pdf([_text_stream("Revenue 100"), b""])
    for settings in (None, install.settings):
        caplog.clear()
        reason = f"OCR failed: {error.__name__}" + (f" in {tool}" if settings is not None else "")
        source = preparation.prepare_source(_REQUEST, raw, settings)
        assert source.coverage[1].limitation == f"No extractable text; {reason}"
        pack = PreparedPack(run=_RUN, sources=(source,))
        found = second_reading.record(pack, lambda _sha: raw, Limits(workers=1), settings=settings)
        assert found["sources"][0]["not_read"] == _unread(reason)
        if settings is not None:
            assert f"OCR failed for page:2: {error.__name__} in {tool}" in caplog.messages
            assert str(install.settings.tessdata_dir) not in caplog.text


@pytest.mark.parametrize("prefix", ["", "v"])
def test_version_and_timeouts(install: _Install, prefix: str) -> None:
    version = "5.4.0.20240606"
    settings = install.settings
    install.banners["--version"] = f"tesseract {prefix}{version}\n".encode()
    readiness = check_ocr(settings)
    assert readiness.ready
    assert readiness.tesseract_version == version
    calls = [("pdftoppm", 30), ("tesseract", 30), ("pdftoppm", 60), ("tesseract", 120)]
    assert install.calls == calls
    assert preparation._tesseract_version() == prefix + version
    assert install.calls == [*calls, ("tesseract", 30)]
    raw = _make_pdf([b""])
    source = preparation.prepare_source(_REQUEST, raw, settings)
    assert source.extractor.endswith(f"+tesseract/{version}")
    pack = PreparedPack(run=_RUN, sources=(source,))
    found = second_reading.record(pack, lambda _sha: raw, Limits(), settings=settings)
    assert found["tesseract"] == version
    assert install.calls.count(("tesseract", 30)) == 4


def test_readiness_time_counts_against_the_second_reading_pack(install: _Install) -> None:
    raw = _make_pdf([_text_stream("Revenue 100"), _text_stream("Revenue 200")])
    source = preparation.prepare_source(_REQUEST, raw)
    pack = PreparedPack(run=_RUN, sources=(source,))
    limits, settings = Limits(pages=1, seconds=10, workers=1), install.settings
    found = second_reading.record(
        pack, lambda _sha: raw, limits, lambda: 10.0 if install.calls else 0.0, settings=settings
    )
    entry = found["sources"][0]
    assert entry["pages"] == []
    assert entry["not_read"] == _unread("time limit reached")
    assert len(install.calls) == 4

    ticks = iter((0.0, 10.0))
    timeout = subprocess.TimeoutExpired("tesseract", 30)
    with patch.object(preparation, "_run_tesseract", side_effect=timeout):
        found = second_reading.record(
            pack, lambda _sha: raw, limits, ticks.__next__, settings=settings
        )
    assert found["sources"][0]["pages"] == []
    assert found["sources"][0]["not_read"] == _unread("OCR unavailable: tesseract timed out")


def test_sample_image_access_denied(install: _Install) -> None:
    open_path = Path.open

    def open_file(path: Path, mode: Literal["rb", "wb"]) -> BinaryIO:
        if path.suffix == ".png" and mode == "rb":
            raise PermissionError("image denied")
        return open_path(path, mode)

    with patch.object(Path, "open", autospec=True, side_effect=open_file):
        result = check_ocr(install.settings)
    assert (result.state, result.component) == ("denied", None)


@pytest.mark.parametrize("step", ["open", "enter", "write", "exit"])
def test_probe_permission_errors(install: _Install, tmp_path: Path, step: str) -> None:
    error = PermissionError("path denied")
    if step == "open":
        with patch.object(Path, "open", autospec=True, side_effect=error) as opened:
            result = check_ocr(install.settings)
        opened.assert_called_once_with(tmp_path / "eng.traineddata", "rb")
        assert (result.state, result.component) == ("denied", "language_data")
        return
    with (
        patch.object(ocr_selection.tempfile, "TemporaryDirectory") as directory,
        patch.object(ocr_selection, "_sample_pdf", wraps=ocr_selection._sample_pdf) as sample,
    ):
        folder = directory.return_value
        folder.__enter__.return_value = str(tmp_path)
        operation = sample if step == "write" else getattr(folder, f"__{step}__")
        operation.side_effect = error
        result = check_ocr(install.settings)
    assert (result.state, result.component) == ("denied", None)
