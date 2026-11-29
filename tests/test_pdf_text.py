"""Unit, property, concurrency, and parity tests for deploy_vii.pdf_text and OCR numeric guards."""

from __future__ import annotations

import hashlib
import io
import json
import logging
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from deploy_vii import pdf_text, preparation
from deploy_vii.pdf_text import (
    ENCRYPTED_PDF_ERROR,
    MAX_PDF_BYTES,
    MAX_PDF_PAGES,
    MAX_PDF_TEXT_CHARS,
    OMITTED_PAGE_TEMPLATE,
    extract_pdf_pages,
    filter_relevant_pages,
    is_relevant_page,
    lines_to_markdown,
    ocr_numeric_warnings,
)
from deploy_vii.preparation import OCR_MARK
from deploy_workflow.model import handoff
from deploy_workflow.owners.cpos_launch import prepare, read_documents
from tests.test_pdf_form_text import make as form_pdf


def _make_pdf(
    streams: list[bytes],
    *,
    user_password: str | None = None,
    owner_password: str | None = None,
) -> bytes:
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    fonts = DictionaryObject({NameObject("/F1"): font})
    for stream in streams:
        page = writer.add_blank_page(612, 792)
        if stream:
            content = DecodedStreamObject()
            content.set_data(stream)
            page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    if user_password is not None or owner_password is not None:
        writer.encrypt(
            user_password=user_password or "",
            owner_password=owner_password or "owner-secret",
        )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _text_stream(text: str, *, y: int = 700) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 12 Tf 72 {y} Td ({escaped}) Tj ET".encode("latin-1")


# --- 1. lines_to_markdown -------------------------------------------------------------------------


def test_lines_to_markdown_formats_numeric_tables_and_preserves_covers_and_pipes() -> None:
    raw = (
        "CREDIT AGREEMENT   EXECUTION VERSION\r\n"
        "BY AND AMONG   BORROWER CORP\r\n"
        "\r"
        "Prose A | B stays verbatim   \r\n"
        "Revenue   1,234.5   -$45\r\n"
        "EBITDA | Adj   345.0   (12)\r\n"
    )
    md = lines_to_markdown(raw)
    assert "\r" not in md
    assert "CREDIT AGREEMENT   EXECUTION VERSION\nBY AND AMONG   BORROWER CORP" in md
    assert "Prose A | B stays verbatim\n" in md
    assert "| Revenue | 1,234.5 | -$45 |" in md
    assert "| --- | --- | --- |" in md
    assert "| EBITDA \\| Adj | 345.0 | (12) |" in md


def test_lines_to_markdown_single_column_negative_numbers_preserved() -> None:
    raw = "Net loss\n(123)\n-123\n-$45\n"
    md = lines_to_markdown(raw)
    assert "(123)" in md
    assert "-123" in md
    assert "-$45" in md


# --- 2. extract_pdf_pages & pypdfium2 / pypdf fallback --------------------------------------------


def test_extract_pdf_pages_with_real_pypdfium2_table_cover_and_form() -> None:
    assert pdf_text._load_pypdfium2() is not None
    raw = _make_pdf(
        [
            b"BT /F1 12 Tf 72 700 Td (CREDIT AGREEMENT   EXECUTION VERSION) Tj ET",
            (
                b"BT /F1 12 Tf 72 700 Td (Revenue) Tj 180 0 Td (1,234.5) Tj 90 0 Td (-$45) Tj ET "
                b"BT /F1 12 Tf 72 680 Td (EBITDA) Tj 180 0 Td (345.0) Tj 90 0 Td ((12)) Tj ET"
            ),
        ]
    )
    pages_md = extract_pdf_pages(raw, markdown=True)
    assert len(pages_md) == 2
    assert "CREDIT AGREEMENT" in pages_md[0]
    assert "| --- |" not in pages_md[0]
    assert "| Revenue | 1,234.5 | -$45 |" in pages_md[1]
    assert "| EBITDA | 345.0 | (12) |" in pages_md[1]

    pages_raw = extract_pdf_pages(raw, markdown=False)
    assert "\r" not in pages_raw[1]
    assert "| Revenue |" not in pages_raw[1]

    form_pages = extract_pdf_pages(form_pdf())
    assert len(form_pages) == 1
    assert "Page heading 2026" in form_pages[0]
    assert "Revenue 4,275.5" in form_pages[0]


def test_extract_pdf_pages_normalizes_crlf_when_markdown_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeTextPage:
        def get_text_bounded(self) -> str:
            return "Line 1\r\nLine 2\rLine 3"

        def close(self) -> None:
            return None

    class _FakePage:
        def get_textpage(self) -> _FakeTextPage:
            return _FakeTextPage()

        def close(self) -> None:
            return None

    class _FakeDoc:
        raw = object()

        def __len__(self) -> int:
            return 1

        def __getitem__(self, index: int) -> _FakePage:
            return _FakePage()

        def close(self) -> None:
            return None

    class _FakeMod:
        PdfiumError = RuntimeError

        @staticmethod
        def PdfDocument(raw: bytes) -> _FakeDoc:
            return _FakeDoc()

    class _FakeRaw:
        @staticmethod
        def FPDF_GetSecurityHandlerRevision(doc_raw: object) -> int:
            return -1

    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: (_FakeMod(), _FakeRaw()))
    pages = extract_pdf_pages(b"%PDF-1.4\nfake", markdown=False)
    assert pages == ["Line 1\nLine 2\nLine 3"]


def test_extract_pdf_pages_refuses_user_and_owner_encrypted_pdfs() -> None:
    user_enc = _make_pdf([_text_stream("Secret")], user_password="user", owner_password="owner")
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        extract_pdf_pages(user_enc)

    owner_enc = _make_pdf([_text_stream("Owner only")], user_password="", owner_password="owner")
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        extract_pdf_pages(owner_enc)


def test_extract_pdf_pages_encrypted_refusal_on_pypdf_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: None)
    user_enc = _make_pdf([_text_stream("Secret")], user_password="user", owner_password="owner")
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        extract_pdf_pages(user_enc)
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        handoff.pdf_cover_pages(user_enc, limit=3)


def test_extract_pdf_pages_corrupt_pdf_falls_back_to_pypdf_and_raises_pypdferror() -> None:
    with pytest.raises(PyPdfError):
        extract_pdf_pages(b"%PDF-1.4\ncorrupt-body")


def test_extract_pdf_pages_falls_back_to_pypdf_on_import_error_and_non_password_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = form_pdf()

    def raise_import_error(name: str) -> Any:
        if name.startswith("pypdfium2"):
            raise ImportError("no pypdfium2")
        return __import__(name)

    monkeypatch.setattr(pdf_text.importlib, "import_module", raise_import_error)
    pages_no_pkg = extract_pdf_pages(raw)
    assert "Revenue 4,275.5" in pages_no_pkg[0]
    assert "reading-order" in pages_no_pkg[0].lower()

    class _FakePdfiumError(RuntimeError):
        def __init__(self, msg: str, err_code: int | None = None) -> None:
            super().__init__(msg)
            self.err_code = err_code

    class _BrokenMod:
        PdfiumError = _FakePdfiumError

        @staticmethod
        def PdfDocument(data: bytes) -> Any:
            raise _FakePdfiumError("format error", err_code=3)

    class _DummyRaw:
        @staticmethod
        def FPDF_GetSecurityHandlerRevision(doc_raw: object) -> int:
            return -1

    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: (_BrokenMod(), _DummyRaw()))
    pages_fallback = extract_pdf_pages(raw)
    assert "Revenue 4,275.5" in pages_fallback[0]
    assert "reading-order" in pages_fallback[0].lower()


def test_extract_pdf_pages_enforces_byte_page_and_char_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="PDF exceeds size limit"):
        extract_pdf_pages(b"x" * (MAX_PDF_BYTES + 1))

    raw = _make_pdf([_text_stream("Page 1"), _text_stream("Page 2")])
    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", 1)
    with pytest.raises(ValueError, match="PDF exceeds page limit"):
        extract_pdf_pages(raw)

    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", MAX_PDF_PAGES)
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 5)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        extract_pdf_pages(raw)

    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: None)
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", MAX_PDF_TEXT_CHARS)
    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", 1)
    with pytest.raises(ValueError, match="PDF exceeds page limit"):
        extract_pdf_pages(raw)

    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", MAX_PDF_PAGES)
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 5)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        extract_pdf_pages(raw)


# --- 3. Concurrency (<= 8 worker threads) ---------------------------------------------------------


def test_extract_pdf_pages_concurrent_6_threads_matches_baseline() -> None:
    pdfs = [
        _make_pdf([_text_stream(f"Doc {idx} Revenue 1,00{idx}.0"), _text_stream("EBITDA 250.0")])
        for idx in range(6)
    ]
    expected = [extract_pdf_pages(doc) for doc in pdfs]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(extract_pdf_pages, doc) for doc in pdfs * 2]
        results = [fut.result(timeout=30) for fut in futures]
    assert results == expected * 2


# --- 4. read_documents vs prepare cover-classification parity -------------------------------------


def test_read_documents_and_prepare_cover_classification_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    cover_pdf = _make_pdf(
        [
            (
                _text_stream("CREDIT AGREEMENT   EXECUTION VERSION", y=700)
                + b" "
                + _text_stream("EXECUTION VERSION", y=680)
            ),
            _text_stream("Table of Contents"),
        ]
    )
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "facility.pdf").write_bytes(cover_pdf)
    (folder / "form_cover.pdf").write_bytes(form_pdf())

    context_path = tmp_path / "context.json"
    sample_ctx = (
        Path(__file__).resolve().parents[1] / "cases/cpdr-context-cutoff/context.json"
    ).read_text()
    context_path.write_text(sample_ctx)

    reading = read_documents(folder)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    prepared = prepare(context_path, folder, tmp_path / "out", config="sol-medium", cap="25")

    assert reading.documents == prepared.documents
    by_source = {doc["source"]: doc for doc in prepared.documents}
    assert by_source["facility.pdf"]["kind"] == "credit_agreement"
    assert by_source["facility.pdf"]["executed"] is True
    assert set(by_source) == {"facility.pdf", "form_cover.pdf"}


# --- 5. filter_relevant_pages ---------------------------------------------------------------------


def test_filter_relevant_pages_preserves_numbers_and_compact_and_fallback() -> None:
    pages = [
        "Cover page 1",
        "Cover page 2",
        "Cover page 3",
        "   ",
        "EXHIBIT INDEX\n10.1 Material Contract\n10.2 Bylaws",
        "Stock-Based Compensation\nRestricted stock units granted and vested in 2024.",
        "Pursuant to the requirements of Section 13 of the Exchange Act, signed below.",
        "Long-Term Debt and Credit Agreement maturities schedule.",
        "Segment Table\n2022   100   200\n2023   150   250\n2024   175   300",
    ]
    preserved = filter_relevant_pages(pages, preserve_page_numbers=True)
    assert len(preserved.pages) == len(pages)
    assert preserved.source_page_count == len(pages)
    assert preserved.kept_page_numbers == (1, 2, 3, 8, 9)
    assert preserved.pages[3] == OMITTED_PAGE_TEMPLATE.format(page=4)
    assert preserved.pages[4] == OMITTED_PAGE_TEMPLATE.format(page=5)
    assert preserved.pages[7] == pages[7]
    assert preserved.pages[8] == pages[8]
    assert preserved.char_reduction_pct > 0.0

    compact = filter_relevant_pages(pages, preserve_page_numbers=False)
    assert compact.kept_page_numbers == (1, 2, 3, 8, 9)
    assert len(compact.pages) == len(compact.kept_page_numbers)
    assert compact.pages == tuple(pages[idx - 1] for idx in compact.kept_page_numbers)

    # All-boilerplate after empty cover must fall back to keeping all pages.
    boilerplate_only = ["", "", "", "Random unindexed boilerplate text without any keywords."]
    fallback = filter_relevant_pages(boilerplate_only, preserve_page_numbers=False)
    assert fallback.pages == tuple(boilerplate_only)
    assert fallback.kept_page_numbers == (1, 2, 3, 4)

    assert is_relevant_page("Small page", 1) is True
    assert is_relevant_page("EXHIBIT INDEX\nLong-Term Debt facility", 5) is True


# --- 6. ocr_numeric_warnings & _Ocr.page() integration --------------------------------------------


def test_ocr_numeric_warnings_flags_tdg_corruptions_and_ignores_benign_tokens() -> None:
    corrupt = "Term Loan § 6.261 and § 6,261; Revolver 1:255 and 1:255.00; Cash $ 6.261"
    assert ocr_numeric_warnings(corrupt) == (
        "section-sign-currency",
        "colon-in-number",
        "dot-thousands-currency",
    )

    benign = (
        "Section § 101, § 2.14, § 7.01, § 10.04(a), § 363, § 409A at 12:30; "
        "ratio 1.2:345 and code 12:345:67; proceeds $6.261 billion or $1.250/gal and $101.25."
    )
    assert ocr_numeric_warnings(benign) == ()


def test_ocr_page_appends_numeric_warning_suffix_and_logs_tag_only(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw = _make_pdf([b""])
    page = PdfReader(io.BytesIO(raw)).pages[0]

    monkeypatch.setattr(preparation.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    monkeypatch.setattr(preparation, "_tesseract_version", lambda: "5.5.0")
    monkeypatch.setattr(
        preparation,
        "_ocr_page",
        lambda src, num, dpi: "Term Loan A   § 6.261   1:255\n",
    )

    ocr = preparation._Ocr(raw)
    try:
        with caplog.at_level(logging.WARNING, logger=preparation.LOGGER.name):
            text, note = ocr.page("page:1", 1, page)
    finally:
        ocr.close()

    assert text == "Term Loan A   § 6.261   1:255\n"
    assert note.startswith(OCR_MARK)
    assert "numeric OCR warning (section-sign-currency, colon-in-number)" in note
    assert "Term Loan A" not in caplog.text
    assert "section-sign-currency" in caplog.text

    # Clean OCR page keeps original note without warning suffix.
    clean_ocr = preparation._Ocr(raw)
    monkeypatch.setattr(preparation, "_ocr_page", lambda src, num, dpi: "Term Loan A 6,261\n")
    try:
        _, clean_note = clean_ocr.page("page:1", 1, page)
    finally:
        clean_ocr.close()
    assert clean_note == f"{OCR_MARK} (tesseract 5.5.0); verify against the original"
    assert isinstance(page, PageObject)
    assert isinstance(json.dumps({"note": note}), str)
    assert hashlib.sha256(raw).hexdigest()


# --- 7. Hypothesis property tests -----------------------------------------------------------------


@given(
    rows=st.lists(
        st.tuples(
            st.text(
                alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\r\n|"),
                min_size=1,
                max_size=15,
            ),
            st.integers(min_value=-99999, max_value=99999),
            st.sampled_from(["-$45", "(123)", "-123", "1,234.5", "0"]),
        ),
        min_size=0,
        max_size=6,
    ),
    eol=st.sampled_from(["\n", "\r\n", "\r"]),
)
def test_lines_to_markdown_property_preserves_digits_and_negatives(
    rows: list[tuple[str, int, str]], eol: str
) -> None:
    raw = eol.join(f"{label}  {num}  {neg}" for label, num, neg in rows)
    result = lines_to_markdown(raw)
    assert "\r" not in result
    for _, num, neg in rows:
        assert str(num) in result
        assert neg in result


@given(text=st.text(max_size=300))
def test_ocr_numeric_warnings_property_valid_deduplicated_tags(text: str) -> None:
    tags = ocr_numeric_warnings(text)
    valid = ("section-sign-currency", "colon-in-number", "dot-thousands-currency")
    assert len(tags) == len(set(tags))
    assert all(tag in valid for tag in tags)
    assert tuple(t for t in valid if t in tags) == tags
