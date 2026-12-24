"""Configured OCR unavailability remains visible at both readers."""

import time
from pathlib import Path

from deploy_vii import preparation, second_reading
from deploy_vii.ocr_runtime import OcrSettings
from deploy_vii.preparation import SourceRequest
from deploy_vii.second_reading import Limits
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
