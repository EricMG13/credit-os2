"""Configured OCR unavailability remains visible at both readers."""

import hashlib
import time
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

from deploy_vii import preparation, second_reading
from deploy_vii.ocr_runtime import OcrReadiness, OcrSettings
from deploy_vii.ocr_selection import check_ocr
from deploy_vii.preparation import SourceRequest
from deploy_vii.second_reading import Limits
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_pdf_text import _make_pdf, _text_stream


def test_missing_selected_pdftoppm_is_recorded_without_path_fallback(tmp_path: Path) -> None:
    (tmp_path / "eng.traineddata").write_bytes(b"")
    settings = OcrSettings(
        pdftoppm=tmp_path / "missing-pdftoppm",
        tesseract=tmp_path / "missing-tesseract",
        tessdata_dir=tmp_path,
    )
    request = SourceRequest(source_id="scan", path="scan.pdf", media_type="application/pdf")
    scan = _make_pdf([b""])
    source = preparation.prepare_source(request, scan, settings)
    assert source.status == "unreadable"
    assert "OCR unavailable: pdftoppm missing" in (source.limitation or "")
    context = second_reading._ReadContext(
        Limits(), 999999.0, time.monotonic, settings, second_reading.check_ocr(settings)
    )
    second = second_reading._read_source(source, scan, context)
    assert "OCR unavailable: pdftoppm missing" in second["not_checked"]

    text = _make_pdf([_text_stream("Revenue 1,003.0 in 2025")])
    source = preparation.prepare_source(request, text, settings)
    assert source.status == "ready"
    second = second_reading._read_source(source, text, context)
    assert second["not_read"] == [
        {"locator": "page:1", "reason": "OCR unavailable: pdftoppm missing"}
    ]


def test_wrong_tool_signature_fails_readiness(tmp_path: Path) -> None:
    (tmp_path / "eng.traineddata").write_bytes(b"data")
    settings = OcrSettings(tmp_path / "echo", tmp_path / "echo", tmp_path)
    with patch.object(preparation, "_run_pdftoppm") as run:
        run.return_value.stdout = b"-v\n"
        run.return_value.stderr = b""
        result = check_ocr(settings)
    assert (result.state, result.component) == ("probe_failed", "pdftoppm")


def test_denied_language_data_is_attributed_before_tool_probe(tmp_path: Path) -> None:
    language = tmp_path / "eng.traineddata"
    language.write_bytes(b"data")
    settings = OcrSettings(tmp_path / "pdf", tmp_path / "tess", tmp_path)
    original = Path.open

    def open_checked(path: Path, *args: object, **kwargs: object):
        if path == language:
            raise PermissionError("denied")
        return original(path, *args, **kwargs)

    with patch.object(Path, "open", open_checked):
        result = check_ocr(settings)
    assert (result.state, result.component) == ("denied", "language_data")


def test_configured_missing_scan_is_incomplete_and_mixed_note_reaches_consumers(
    tmp_path: Path,
) -> None:
    settings = OcrSettings(tmp_path / "pdf", tmp_path / "tess", tmp_path)
    unavailable = OcrReadiness(state="missing", component="tesseract")
    with patch.object(preparation, "check_ocr", return_value=unavailable):
        scan = _make_pdf([b""])
        pages = preparation.ocr_pdf_pages(scan, [""], settings)
        assert pages == ["[No extractable text; OCR unavailable: tesseract missing]"]
        assert preparation.last_ocr_had_failure()
        mixed = _make_pdf([_text_stream("Revenue 100"), b""])
        pages = preparation.ocr_pdf_pages(mixed, ["Revenue 100", ""], settings)
    assert "OCR unavailable: tesseract missing" in pages[1]
    rows = cpos_launch._page_rows(pages)
    extracts = tmp_path / "source-text"
    extracts.mkdir()
    (extracts / "report.pdf").write_bytes(rows)
    assert (
        cpos_launch._read_pinned_source_text(
            tmp_path, "report.pdf", hashlib.sha256(rows).hexdigest()
        )
        is None
    )
    with (
        patch.object(handoff, "_PAGE_TEXT", OrderedDict()),
        patch.object(handoff, "_read_pages", return_value=pages),
    ):
        assert handoff.pages_with_status("report.pdf", mixed)[1]
        assert handoff.pages_with_status("report.pdf", mixed)[1]
