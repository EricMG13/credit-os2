"""CP-OS handoffs read a PDF page through the OCR fallback (CP1H-R23.23, #759's image pages)."""

from __future__ import annotations

import logging
import shutil
import subprocess
import zlib
from pathlib import Path

import pytest
from pypdf.errors import DependencyError, PyPdfError

from deploy_vii import pdf_text, preparation
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_pdf_text import (
    CHART_OCR,
    FOOTER,
    _blank_image_pdf,
    _image_page_pdf,
    _make_pdf,
    _mock_ocr,
    _raster,
    _text_stream,
)

NO_LAYER = "[OCR text: the page has no text layer (tesseract 5.5.0); verify against the original]\n"
ADDED = (
    "[OCR text added after the page's own text: the page is mostly an image with little text, "
    "and a chart or diagram there may be read incompletely (tesseract 5.5.0); verify against "
    "the original]\n"
)


def test_a_page_with_no_text_layer_gets_marked_ocr_text(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_pdf([_text_stream(FOOTER), b""])
    calls = _mock_ocr(monkeypatch, "Revenue   1,003.0   2025\n")
    pages = handoff._read_pages("report.pdf", raw)
    assert calls == [2]
    assert pages[0] == pdf_text.extract_pdf_pages(raw)[0]
    assert pages[1] == NO_LAYER + pdf_text.lines_to_markdown("Revenue   1,003.0   2025\n")


def test_an_image_page_with_a_footer_gets_ocr_text_after_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _blank_image_pdf(1000, 700)
    own = pdf_text.extract_pdf_pages(raw)[0]
    assert FOOTER in own
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    assert handoff._read_pages("report.pdf", raw) == [
        f"{own}\n\n{ADDED}{pdf_text.lines_to_markdown(CHART_OCR)}"
    ]
    assert calls == [1]


def test_an_image_page_says_so_when_ocr_adds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _blank_image_pdf(1000, 700)
    own = pdf_text.extract_pdf_pages(raw)[0]
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    assert handoff._read_pages("report.pdf", raw) == [
        f"{own}\n\n[{preparation.IMAGE_PAGE}; {preparation.OCR_MISSING}]"
    ]


def test_a_blank_page_stays_blank_when_ocr_finds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Launch refuses a PDF with no readable text: a note must not make it look readable."""
    raw = _make_pdf([b""])
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    assert handoff._read_pages("scan.pdf", raw) == [""]
    _mock_ocr(monkeypatch, "  \n")
    assert handoff._read_pages("scan.pdf", raw) == [""]


def test_an_ordinary_pdf_is_not_parsed_again_or_ocrd(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = (_text_stream("Revenue rose 4,275.5 in 2025", y=700 - 14 * i) for i in range(12))
    raw = _make_pdf([b" ".join(lines)])

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("an ordinary PDF must not be read again")

    monkeypatch.setattr(preparation, "PdfReader", refuse)
    assert handoff._read_pages("report.pdf", raw) == pdf_text.extract_pdf_pages(raw)


@pytest.mark.skipif(
    not (shutil.which("pdftoppm") and shutil.which("tesseract")),
    reason="pdftoppm and tesseract are needed to OCR a real image",
)
def test_real_ocr_reaches_the_handoff_page(tmp_path: Path) -> None:
    pixels, width, height = _raster(tmp_path, ["Holdco Limited", "100% Opco GmbH", "75% Finco"])
    raw = _image_page_pdf(pixels, width, height)
    page = handoff._read_pages("report.pdf", raw)[0]
    own, _, ocr = page.partition("\n\n[OCR text added after the page's own text")
    assert own == pdf_text.extract_pdf_pages(raw)[0]
    for word in ("Holdco", "Opco", "Finco", "75%"):
        assert word in ocr


def test_markdown_table_marks_do_not_count_as_page_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """20 label rows (160 visible characters) become a Markdown table of over 200: the page is
    still mostly an image."""
    raw = _blank_image_pdf(1000, 700, text="Opco 75 12", lines=20)
    own = pdf_text.extract_pdf_pages(raw)[0]
    assert "| --- |" in own
    assert sum(not char.isspace() for char in own) >= preparation.OCR_TEXT_LIMIT
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    handoff._read_pages("report.pdf", raw)
    assert calls == [1]


def test_the_run_start_reading_accepts_a_scan_the_launch_accepts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run-start page reads only first pages (`cover_only`); a wholly scanned PDF, read in
    full by OCR at launch, must not be refused there as having no text."""
    handoff._PAGE_TEXT.clear()  # not read before in this process
    raw = _make_pdf([b"", b"", b""])
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    folder = tmp_path / "sources"
    folder.mkdir()
    (folder / "scan.pdf").write_bytes(raw)
    covers = cpos_launch._issuer_files(folder, tmp_path / ".no", tmp_path, cover_only=True)[3]
    _name, first_pages, readable = covers["scan.pdf"]
    assert readable
    assert "Net debt 4,003.0 2025" in first_pages[0]
    assert first_pages[0].startswith(f"[{preparation.OCR_MARK}")


CAP_NOTE = "[No extractable text; OCR page cap reached]"
FAILED_NOTE = "[No extractable text; OCR failed: TimeoutExpired]"


def test_a_scanned_page_past_the_ocr_cap_says_it_was_not_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([b""] * 25)
    calls = _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    pages = handoff._read_pages("scan.pdf", raw)
    read = NO_LAYER + pdf_text.lines_to_markdown("Net debt 4,003.0 2025\n")
    assert calls == list(range(1, 21))
    assert pages == [read] * 20 + [CAP_NOTE] * 5


def test_a_long_scan_that_ocr_reads_nothing_from_stays_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No page of the file is readable, so launch must still refuse it."""
    raw = _make_pdf([b""] * 25)
    _mock_ocr(monkeypatch, "  \n")
    assert handoff._read_pages("scan.pdf", raw) == [""] * 25


def test_a_page_ocr_fails_on_says_so_beside_readable_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream(FOOTER), b""])
    _mock_ocr(monkeypatch, subprocess.TimeoutExpired("tesseract", 120))
    pages = handoff._read_pages("report.pdf", raw)
    assert pages == [pdf_text.extract_pdf_pages(raw)[0], FAILED_NOTE]


def test_a_scan_ocr_fails_on_entirely_stays_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_pdf([b"", b""])
    _mock_ocr(monkeypatch, subprocess.TimeoutExpired("tesseract", 120))
    assert handoff._read_pages("scan.pdf", raw) == ["", ""]


def test_a_scanned_page_says_the_ocr_tools_are_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_pdf([_text_stream(FOOTER), b""])
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    assert handoff._read_pages("report.pdf", raw)[1] == f"[{preparation.OCR_UNAVAILABLE}]"


def test_a_page_ocr_errors_on_says_so_beside_readable_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream(FOOTER), b""])
    _mock_ocr(monkeypatch, subprocess.CalledProcessError(1, "tesseract"))
    pages = handoff._read_pages("report.pdf", raw)
    assert pages[1] == "[No extractable text; OCR failed: CalledProcessError]"


def test_run_start_and_launch_refuse_a_long_scan_alike_without_ocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the OCR tools missing, a 25-page scan has no readable page: the run-start page and
    the launch give the same refusal, whichever reads it first."""
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    folder = tmp_path / "sources"
    folder.mkdir()
    (folder / "scan.pdf").write_bytes(_make_pdf([b""] * 25))
    message = "--sources: scan.pdf has no extractable text (scanned image?)"
    for order in ((True, False), (False, True)):
        handoff._PAGE_TEXT.clear()
        for cover_only in order:
            with pytest.raises(cpos_launch.LaunchRefused) as refused:
                cpos_launch._issuer_files(folder, tmp_path / ".no", tmp_path, cover_only=cover_only)
            assert str(refused.value) == message


def test_permanent_ocr_outcomes_are_cached_in_page_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deterministic OCR outcomes (missing tools and legitimately blank scans) are cached."""
    handoff._PAGE_TEXT.clear()
    mixed = _make_pdf([_text_stream(FOOTER), b""])
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    assert handoff._pages("report.pdf", mixed)[1] == f"[{preparation.OCR_UNAVAILABLE}]"
    assert len(handoff._PAGE_TEXT) == 1

    img = _blank_image_pdf(1000, 700)
    assert preparation.OCR_MISSING in handoff._pages("chart.pdf", img)[0]
    assert len(handoff._PAGE_TEXT) == 2

    handoff._PAGE_TEXT.clear()
    calls = _mock_ocr(monkeypatch, "  \n")
    blank = _make_pdf([b""])
    assert handoff._pages("blank.pdf", blank) == [""]
    assert handoff._pages("blank.pdf", blank) == [""]
    assert calls == [1]
    assert len(handoff._PAGE_TEXT) == 1


def test_transient_ocr_failure_retries_and_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A transient OCR failure does not poison `_PAGE_TEXT` and recovers on retry."""
    handoff._PAGE_TEXT.clear()
    mixed = _make_pdf([_text_stream(FOOTER), b""])
    _mock_ocr(monkeypatch, subprocess.TimeoutExpired("tesseract", 120))
    assert handoff._pages("report.pdf", mixed)[1] == FAILED_NOTE
    assert handoff._PAGE_TEXT == {}

    _mock_ocr(monkeypatch, "Revenue 1,003.0 2025\n")
    got = handoff._pages("report.pdf", mixed)
    assert got[1] == NO_LAYER + pdf_text.lines_to_markdown("Revenue 1,003.0 2025\n")
    assert len(handoff._PAGE_TEXT) == 1
    assert handoff._OCR_TRANSIENT_FAILURES == {}

    handoff._PAGE_TEXT.clear()
    scan = _make_pdf([b"", b""])
    _mock_ocr(monkeypatch, subprocess.TimeoutExpired("tesseract", 120))
    assert handoff._pages("scan.pdf", scan) == ["", ""]
    assert handoff._PAGE_TEXT == {}

    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    expected = NO_LAYER + pdf_text.lines_to_markdown("Net debt 4,003.0 2025\n")
    assert handoff._pages("scan.pdf", scan) == [expected] * 2
    assert len(handoff._PAGE_TEXT) == 1


def test_persistent_ocr_failure_caches_after_retry_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Persistent OCR timeouts cache after bounded retries rather than re-running forever."""
    handoff._PAGE_TEXT.clear()
    mixed = _make_pdf([_text_stream(FOOTER), b""])
    calls = _mock_ocr(monkeypatch, subprocess.TimeoutExpired("tesseract", 120))

    assert handoff._pages("report.pdf", mixed)[1] == FAILED_NOTE
    assert handoff._PAGE_TEXT == {}
    assert handoff._pages("report.pdf", mixed)[1] == FAILED_NOTE
    assert handoff._PAGE_TEXT == {}
    assert handoff._pages("report.pdf", mixed)[1] == FAILED_NOTE
    assert len(handoff._PAGE_TEXT) == 1
    assert handoff._OCR_TRANSIENT_FAILURES == {}
    assert calls == [2, 2, 2]

    # Subsequent calls hit the cache without invoking OCR again.
    assert handoff._pages("report.pdf", mixed)[1] == FAILED_NOTE
    assert calls == [2, 2, 2]


def test_ocr_pdf_pages_counts_text_layer_towards_max_pdf_text_chars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream("Revenue 1,003.0"), b""])
    pages = pdf_text.extract_pdf_pages(raw)
    _mock_ocr(monkeypatch, "Net debt 4,003.0\n")
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", len(pages[0]) + 5)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        preparation.ocr_pdf_pages(raw, pages)


def test_ocr_pdf_pages_enforces_max_pdf_text_chars(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_pdf([b""])
    _mock_ocr(monkeypatch, "Revenue 1,003.0 2025\n")
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 10)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        preparation.ocr_pdf_pages(raw, [""])


@pytest.mark.parametrize(
    "error",
    [
        PyPdfError("bad pdf"),
        DependencyError("cryptography missing"),
        NotImplementedError("unsupported filter"),
        zlib.error("bad deflate"),
        EOFError("truncated"),
        IndexError("bad xref"),
        RecursionError("self reference"),
        ValueError("bad value"),
    ],
)
def test_ocr_pdf_pages_skips_malformed_pdf_with_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    def boom(*_args: object, **_kwargs: object) -> object:
        raise error

    monkeypatch.setattr(preparation, "PdfReader", boom)
    pages = [""]
    with caplog.at_level(logging.WARNING, logger=preparation.LOGGER.name):
        assert preparation.ocr_pdf_pages(b"%PDF-1.4\n", pages) == pages
    assert "OCR fallback skipped" in caplog.text


@pytest.mark.parametrize(
    "error",
    [
        DependencyError("brotli missing"),
        NotImplementedError("unsupported filter /BrotliDecode"),
        zlib.error("bad deflate"),
        EOFError("truncated"),
        IndexError("bad xobject"),
    ],
)
def test_mostly_image_catches_pdf_reader_errors_and_skips_ocr_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    raw = _make_pdf([_text_stream(FOOTER)])
    pages = [FOOTER]

    def boom(*_args: object, **_kwargs: object) -> int:
        raise error

    monkeypatch.setattr(preparation, "_largest_image", boom)
    with caplog.at_level(logging.WARNING, logger=preparation.LOGGER.name):
        assert preparation.ocr_pdf_pages(raw, pages) == pages
    assert "Image inspection failed; page not OCR'd" in caplog.text
