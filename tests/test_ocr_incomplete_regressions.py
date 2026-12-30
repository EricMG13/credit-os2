"""Regression checks for incomplete OCR cache handling."""

import hashlib
import json
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

import pytest

from deploy_vii import preparation
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_pdf_text import _make_pdf, _text_stream


def test_legacy_unavailable_ocr_preserves_baseline() -> None:
    scan = _make_pdf([b""])
    with (
        patch.object(preparation.shutil, "which", return_value=None),
        patch.object(handoff, "_PAGE_TEXT", OrderedDict()),
        patch.object(handoff, "_read_pages", wraps=handoff._read_pages) as counted,
    ):
        statuses = [handoff.pages_with_status("report.pdf", scan)[1] for _ in range(3)]
    assert statuses == [False, False, False]
    assert counted.call_count == 1


def test_configured_unavailable_ocr_cannot_be_a_pinned_extract(tmp_path: Path) -> None:
    extracts = tmp_path / "source-text"
    extracts.mkdir()
    payload = (
        json.dumps({"page": 1, "text": "[OCR unavailable: pdftoppm missing]"}) + "\n"
    ).encode()
    (extracts / "report.jsonl").write_bytes(payload)
    assert preparation.OCR_MISSING == "OCR unavailable: pdftoppm or tesseract not found"
    assert (
        cpos_launch._read_pinned_source_text(
            tmp_path, "report.jsonl", hashlib.sha256(payload).hexdigest()
        )
        is None
    )


def test_source_text_with_unavailable_words_keeps_expected_pin(tmp_path: Path) -> None:
    text = "OCR unavailable: archive metadata shows Revenue 1,003.0 in 2025."
    raw = _make_pdf([_text_stream(text)])
    with patch.object(handoff, "_PAGE_TEXT", OrderedDict()):
        pages, incomplete = handoff.pages_with_status("report.pdf", raw)
        assert len(pages) == 1 and text in pages[0]
        assert not incomplete
        rows = cpos_launch._page_rows(pages)
        digest = hashlib.sha256(rows).hexdigest()
        (tmp_path / "source-text").mkdir()
        (tmp_path / "source-text" / "report.pdf").write_bytes(rows)
        assert cpos_launch._read_pinned_source_text(tmp_path, "report.pdf", digest) == pages
        stage = cpos_launch._PdfStage(
            tmp_path, None, False, {}, frozenset(), {"report.pdf": digest}
        )
        assert cpos_launch._pdf_source_pages("report.pdf", raw, stage) == pages
        assert stage.converted["source-text/report.pdf"] == rows


@pytest.mark.parametrize(
    "page",
    [
        "[OCR unavailable: pdftoppm missing]",
        "[No extractable text; OCR unavailable: tesseract denied]",
        "Some text\n\n[" + preparation.IMAGE_PAGE + "; OCR unavailable: language_data missing]",
        "[" + preparation.NO_TEXT + "; " + preparation.OCR_MISSING + "]",
    ],
)
def test_genuine_unavailable_notes_are_not_pinned(tmp_path: Path, page: str) -> None:
    rows = cpos_launch._page_rows([page])
    (tmp_path / "source-text").mkdir()
    (tmp_path / "source-text" / "report.pdf").write_bytes(rows)
    assert (
        cpos_launch._read_pinned_source_text(
            tmp_path, "report.pdf", hashlib.sha256(rows).hexdigest()
        )
        is None
    )
    with (
        patch.object(handoff, "_PAGE_TEXT", OrderedDict()),
        patch.object(handoff, "_read_pages", return_value=[page]),
    ):
        assert handoff.pages_with_status("report.pdf", b"%PDF-test")[1]
        assert handoff.pages_with_status("report.pdf", b"%PDF-test")[1]


def test_unavailable_note_requires_the_emitted_shape_and_path_free_reason() -> None:
    assert not preparation.has_ocr_unavailable_note("ordinary text " + preparation.OCR_MISSING)
    assert not preparation.has_ocr_unavailable_note(
        "Source text\n\n[OCR unavailable: pdftoppm missing]"
    )
    assert not preparation.has_ocr_unavailable_note(
        "[No extractable text; OCR unavailable: pdftoppm C:\\tools\\pdftoppm.exe missing]"
    )
