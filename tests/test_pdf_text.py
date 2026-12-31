"""Unit, property, concurrency, and parity tests for deploy_vii.pdf_text and OCR numeric guards."""

from __future__ import annotations

import hashlib
import io
import logging
import shutil
import subprocess
import sys
import textwrap
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pypdf import PasswordType, PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions
from pypdf.errors import DependencyError, PyPdfError
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from deploy_vii import pdf_text, preparation, second_reading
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
    pypdf_reader_context,
)
from deploy_vii.preparation import OCR_MARK
from deploy_workflow import financial_workflow
from deploy_workflow.model import handoff
from deploy_workflow.owners.cpos_launch import LaunchRefused, prepare, read_documents
from tests.test_pdf_form_text import FORM_ONLY, make_form
from tests.test_pdf_form_text import make as form_pdf


def _make_pdf(
    streams: list[bytes],
    *,
    user_password: str | None = None,
    owner_password: str | None = None,
    permissions_flag: int = -4,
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
            permissions_flag=UserAccessPermissions(permissions_flag),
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
    pytest.importorskip("pypdfium2")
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
    owner_no_copy = _make_pdf(
        [_text_stream("No copy")],
        user_password="",
        owner_password="owner",
        permissions_flag=-4 & ~pdf_text.PDF_COPY_PERMISSION_BIT,
    )
    for refused in (user_enc, owner_no_copy):
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            extract_pdf_pages(refused)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            handoff.pdf_cover_pages(refused, limit=3)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            preparation.pdf_content(refused)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            second_reading._dpis(refused)

    owner_copy_ok = _make_pdf(
        [_text_stream("Owner copy ok")],
        user_password="",
        owner_password="owner",
        permissions_flag=-4,
    )
    assert extract_pdf_pages(owner_copy_ok) == ["Owner copy ok"]
    assert handoff.pdf_cover_pages(owner_copy_ok, limit=3) == ["Owner copy ok"]
    assert "Owner copy ok" in preparation.pdf_content(owner_copy_ok).spans[0].text
    assert second_reading._dpis(owner_copy_ok) == [300]


def test_extract_pdf_pages_encrypted_refusal_on_pypdf_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: None)
    user_enc = _make_pdf([_text_stream("Secret")], user_password="user", owner_password="owner")
    owner_no_copy = _make_pdf(
        [_text_stream("No copy")],
        user_password="",
        owner_password="owner",
        permissions_flag=-4 & ~pdf_text.PDF_COPY_PERMISSION_BIT,
    )
    for refused in (user_enc, owner_no_copy):
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            extract_pdf_pages(refused)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            handoff.pdf_cover_pages(refused, limit=3)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            preparation.pdf_content(refused)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            second_reading._dpis(refused)

    owner_copy_ok = _make_pdf(
        [_text_stream("Owner copy ok")],
        user_password="",
        owner_password="owner",
        permissions_flag=pdf_text.PDF_COPY_PERMISSION_BIT,
    )
    assert extract_pdf_pages(owner_copy_ok) == ["Owner copy ok"]
    assert handoff.pdf_cover_pages(owner_copy_ok, limit=3) == ["Owner copy ok"]
    assert "Owner copy ok" in preparation.pdf_content(owner_copy_ok).spans[0].text
    assert second_reading._dpis(owner_copy_ok) == [300]


def test_extract_pdf_pages_corrupt_pdf_falls_back_to_pypdf_and_raises_pypdferror() -> None:
    with pytest.raises(PyPdfError):
        extract_pdf_pages(b"%PDF-1.4\ncorrupt-body")


def test_extract_pdf_pages_falls_back_when_pdfium_import_is_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import_module = pdf_text.importlib.import_module

    def blocked_pdfium(name: str, package: str | None = None) -> ModuleType:
        if name == "pypdfium2":
            raise OSError("PDFium blocked by machine policy")
        return import_module(name, package)

    monkeypatch.setattr(pdf_text.importlib, "import_module", blocked_pdfium)
    raw = _make_pdf([_text_stream("Readable text")])
    assert extract_pdf_pages(raw) == ["Readable text"]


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
    with pypdf_reader_context():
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


# --- 8. Security & resource-cap regressions -------------------------------------------------------


def _make_xref_pdf(objs: list[bytes], trailer_extra: str = "") -> bytes:
    out = bytearray(b"%PDF-1.7\n")
    offsets = [0]
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    trailer = (
        f"trailer << /Root 1 0 R /Size {len(offsets)} {trailer_extra} >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    )
    out.extend(trailer.encode("ascii"))
    return bytes(out)


def _aes256_r6_pdf() -> bytes:
    encrypt_dict = (
        b"<< /Filter /Standard /V 5 /R 6 /Length 256 /O <"
        + b"aa" * 48
        + b"> /U <"
        + b"bb" * 48
        + b"> /OE <"
        + b"cc" * 32
        + b"> /UE <"
        + b"dd" * 32
        + b"> /P -4 /Perms <"
        + b"ee" * 16
        + b"> /CF << /StdCF << /AuthEvent /DocOpen /CFM /AESV3 /Length 32 >> >> "
        + b"/StmF /StdCF /StrF /StdCF >>"
    )
    file_id = b"0123456789abcdef0123456789abcdef"
    return _make_xref_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            b"<< /Length 2 >>\nstream\nBT\nendstream",
            encrypt_dict,
        ],
        trailer_extra=(
            f"/Encrypt 5 0 R /ID [<{file_id.decode('ascii')}><{file_id.decode('ascii')}>]"
        ),
    )


def _unsupported_filter_pdf(filter_name: str) -> bytes:
    return _make_xref_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            f"<< /Filter /{filter_name} /Length 4 >>\nstream\nabcd\nendstream".encode("ascii"),
        ]
    )


def test_lines_to_markdown_caps_table_cols_and_cells_and_rechecks_markdown_chars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1) Row exceeding MAX_TABLE_COLS is emitted raw without quadratic padding.
    wide_row = "\t".join(["1"] * (pdf_text.MAX_TABLE_COLS + 100))
    narrow_rows = "\n".join(["a\t1"] * 200)
    raw_wide = wide_row + "\n" + narrow_rows
    md_wide = lines_to_markdown(raw_wide)
    assert len(md_wide) < len(raw_wide) * 3
    assert wide_row in md_wide

    # 2) Table within MAX_TABLE_COLS whose cells > MAX_TABLE_CELLS falls back to raw lines.
    cols = pdf_text.MAX_TABLE_COLS
    rows = (pdf_text.MAX_TABLE_CELLS // cols) + 5
    big_table_lines = ["  ".join(["1"] * cols) for _ in range(rows)]
    raw_big = "\n".join(big_table_lines)
    md_big = lines_to_markdown(raw_big)
    assert "| --- |" not in md_big
    assert md_big == raw_big

    # 3) extract_pdf_pages(..., markdown=True) enforces MAX_PDF_TEXT_CHARS after formatting.
    table_page = _text_stream("Row   1   2", y=700) + b" " + _text_stream("Val   3   4", y=680)
    pdf = _make_pdf([table_page])
    raw_pages = extract_pdf_pages(pdf, markdown=False)
    raw_total = sum(len(page) for page in raw_pages)
    md_pages = extract_pdf_pages(pdf, markdown=True)
    md_total = sum(len(page) for page in md_pages)
    assert md_total > raw_total
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", raw_total)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        extract_pdf_pages(pdf, markdown=True)


def test_security_revision_fail_closed_and_pypdf_dependency_notimplemented_translation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain_pdf = _make_pdf([_text_stream("Plain")])

    class _DummyDoc:
        raw = object()

        def __len__(self) -> int:
            return 1

        def __getitem__(self, index: int) -> Any:
            raise AssertionError("must not read pages before security check")

        def close(self) -> None:
            return None

    class _DummyMod:
        PdfiumError = RuntimeError

        @staticmethod
        def PdfDocument(raw: bytes) -> _DummyDoc:
            return _DummyDoc()

    for bad_raw_mod in (
        object(),
        type("BoolTrue", (), {"FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: True)})(),
        type("BoolFalse", (), {"FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: False)})(),
        type("NoneRev", (), {"FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: None)})(),
        type("RevZero", (), {"FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: 0)})(),
    ):
        monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda r=bad_raw_mod: (_DummyMod(), r))
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            extract_pdf_pages(plain_pdf)

    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: None)

    aes_pdf = _aes256_r6_pdf()
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        extract_pdf_pages(aes_pdf)
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        handoff.pdf_cover_pages(aes_pdf, limit=3)
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        preparation.pdf_content(aes_pdf)
    src_aes = preparation.prepare_source(
        preparation.SourceRequest(source_id="aes", path="aes.pdf", media_type="application/pdf"),
        aes_pdf,
    )
    assert src_aes.status == "unreadable"
    assert src_aes.extraction_status == "blocked"
    assert ENCRYPTED_PDF_ERROR in (src_aes.limitation or "")

    custom_sec = _make_xref_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            b"<< /Length 2 >>\nstream\nBT\nendstream",
            b"<< /Filter /CustomSec /V 1 /R 2 >>",
        ],
        trailer_extra="/Encrypt 5 0 R",
    )
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        extract_pdf_pages(custom_sec)
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        handoff.pdf_cover_pages(custom_sec, limit=3)

    for filter_name in ("BrotliDecode", "FooFilter"):
        bad_filter = _unsupported_filter_pdf(filter_name)
        with pytest.raises(PyPdfError):
            extract_pdf_pages(bad_filter)
        with pytest.raises(PyPdfError):
            handoff.pdf_cover_pages(bad_filter, limit=3)
        src_filter = preparation.prepare_source(
            preparation.SourceRequest(
                source_id=filter_name, path=f"{filter_name}.pdf", media_type="application/pdf"
            ),
            bad_filter,
        )
        assert src_filter.status == "unreadable"

    class _AttrErrorReader:
        is_encrypted = False

        @property
        def pages(self) -> Any:
            raise AttributeError("damaged page tree")

    monkeypatch.setattr("pypdf.PdfReader", lambda *args, **kwargs: _AttrErrorReader())
    with pytest.raises(PyPdfError, match="Damaged PDF structure"):
        handoff._read_pypdf_cover(plain_pdf, 3)


def test_pdfium_count_chars_precaps_allocation_and_pypdf_checks_stream_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _ExplodingTextPage:
        def count_chars(self) -> int:
            return pdf_text.MAX_PDF_TEXT_CHARS + 1

        def get_text_bounded(self) -> str:
            raise AssertionError("get_text_bounded must not allocate after count_chars overflow")

        def close(self) -> None:
            return None

    class _FakePage:
        def get_textpage(self) -> _ExplodingTextPage:
            return _ExplodingTextPage()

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
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        extract_pdf_pages(b"%PDF-1.4\nfake")

    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: None)
    big_stream_pdf = _make_pdf([_text_stream("A" * 200)])
    monkeypatch.setattr(pdf_text, "MAX_PDF_BYTES", 500)
    assert len(big_stream_pdf) > 500
    # Lower MAX_PDF_BYTES only inside _extract_with_pypdf via monkeypatch after raw check
    monkeypatch.setattr(pdf_text, "MAX_PDF_BYTES", 50)
    with pytest.raises(ValueError, match="PDF page content stream exceeds size limit"):
        pdf_text._extract_with_pypdf(big_stream_pdf)


def test_pdf_pages_handles_dependency_error_and_notimplemented_per_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream("Page 1")])
    with pypdf_reader_context():
        page = PdfReader(io.BytesIO(raw)).pages[0]
    ocr = preparation._Ocr(raw)
    try:
        monkeypatch.setattr(
            preparation,
            "pdf_page_text",
            lambda _page: (_ for _ in ()).throw(DependencyError("brotli is required")),
        )
        extraction = preparation._pdf_pages([page], ocr)
        assert extraction.coverage[0].status == "unreadable"

        monkeypatch.setattr(
            preparation,
            "pdf_page_text",
            lambda _page: (_ for _ in ()).throw(
                NotImplementedError("Unsupported filter /FooFilter")
            ),
        )
        extraction2 = preparation._pdf_pages([page], ocr)
        assert extraction2.coverage[0].status == "unreadable"

        monkeypatch.setattr(
            preparation,
            "pdf_page_text",
            lambda _page: (_ for _ in ()).throw(
                DependencyError("cryptography>=3.1 is required for AES algorithm")
            ),
        )
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            preparation._pdf_pages([page], ocr)
    finally:
        ocr.close()


def test_handoff_pdf_cover_pages_enforces_size_page_and_char_caps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    with pytest.raises(ValueError, match="PDF exceeds size limit"):
        handoff.pdf_cover_pages(b"x" * (MAX_PDF_BYTES + 1), limit=3)

    blank_many = _make_pdf([b""] * 4)
    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", 3)
    with pytest.raises(ValueError, match="PDF exceeds page limit"):
        handoff.pdf_cover_pages(blank_many, limit=3)

    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", MAX_PDF_PAGES)
    text_pdf = _make_pdf([_text_stream("1234567890")])
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 5)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        handoff.pdf_cover_pages(text_pdf, limit=3)


def test_lines_to_markdown_aborts_incrementally_at_max_chars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    block = "\n".join(["\t".join(["1"] * 64)] + ["a\t1" for _ in range(311)])
    many_blocks = "\n\n".join([block] * 20)
    total_lines = len(many_blocks.splitlines())
    seen_lines = 0
    orig_split = pdf_text._split_table_cells

    def counting_split(line: str) -> list[str] | None:
        nonlocal seen_lines
        seen_lines += 1
        return orig_split(line)

    monkeypatch.setattr(pdf_text, "_split_table_cells", counting_split)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        lines_to_markdown(many_blocks, max_chars=1_000)
    assert seen_lines < total_lines // 5

    # Exact boundary and max_chars=None remain valid.
    assert lines_to_markdown("1234", max_chars=4) == "1234"
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        lines_to_markdown("12345", max_chars=4)
    assert lines_to_markdown("a  1\nb  2", max_chars=None).startswith("| a | 1 |")


def test_extract_pdf_pages_passes_remaining_char_budget_to_lines_to_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p1 = _text_stream("Row   1   2", y=700) + b" " + _text_stream("Val   3   4", y=680)
    p2 = _text_stream("Next   5   6", y=700) + b" " + _text_stream("More   7   8", y=680)
    pdf = _make_pdf([p1, p2])
    md_p1_len = len(lines_to_markdown(extract_pdf_pages(pdf, markdown=False)[0]))

    seen_budgets: list[int | None] = []
    orig_l2m = pdf_text.lines_to_markdown

    def spy_l2m(raw: str, *, max_chars: int | None = pdf_text.MAX_PDF_TEXT_CHARS) -> str:
        seen_budgets.append(max_chars)
        return orig_l2m(raw, max_chars=max_chars)

    monkeypatch.setattr(pdf_text, "lines_to_markdown", spy_l2m)
    budget = md_p1_len + 10
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", budget)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        extract_pdf_pages(pdf, markdown=True)
    assert seen_budgets == [budget, 10]


def test_is_pypdf_encryption_error_handles_subfilter_stmf_strf_eff_and_crypt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for msg in (
        "/SubFilter NOT supported",
        "StmF Method /MyCustomCFM NOT supported!",
        "StrF Method /MyCustomCFM NOT supported!",
        "EFF Method /MyCustomCFM NOT supported!",
        "Unsupported filter /Crypt",
    ):
        assert pdf_text.is_pypdf_encryption_error(NotImplementedError(msg)) is True
    assert (
        pdf_text.is_pypdf_encryption_error(NotImplementedError("Unsupported filter /Foo")) is False
    )

    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: None)
    subfilter_pdf = _make_xref_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            b"<< /Length 2 >>\nstream\nBT\nendstream",
            b"<< /Filter /Standard /SubFilter /adbe.pkcs7.s5 /V 4 /R 4 /O <"
            + b"aa" * 32
            + b"> /U <"
            + b"bb" * 32
            + b"> /P -4 >>",
        ],
        trailer_extra="/Encrypt 5 0 R",
    )
    stmf_pdf = _make_xref_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            b"<< /Length 2 >>\nstream\nBT\nendstream",
            b"<< /Filter /Standard /V 4 /R 4 /O <"
            + b"aa" * 32
            + b"> /U <"
            + b"bb" * 32
            + b"> /P -4 /CF << /StdCF << /CFM /MyCustomCFM >> >> /StmF /StdCF >>",
        ],
        trailer_extra="/Encrypt 5 0 R",
    )
    crypt_pdf = _make_xref_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            (
                b"<< /Filter /Crypt /DecodeParms << /Type /CryptFilterDecodeParms /Name /StdCF >> "
                b"/Length 4 >>\nstream\nabcd\nendstream"
            ),
        ]
    )
    for enc_pdf in (subfilter_pdf, stmf_pdf, crypt_pdf):
        monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            extract_pdf_pages(enc_pdf)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            handoff.pdf_cover_pages(enc_pdf, limit=3)


def test_handoff_pdf_cover_pages_refuses_oversized_content_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pypdf.generic import ArrayObject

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
    stream = DecodedStreamObject()
    stream.set_data(b" " * 10_000)
    stream = stream.flate_encode()
    ref = writer._add_object(stream)
    page = writer.add_blank_page(612, 792)
    page[NameObject("/Contents")] = ArrayObject([ref] * 10)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    buf = io.BytesIO()
    writer.write(buf)
    bomb_pdf = buf.getvalue()
    assert len(bomb_pdf) < 50_000

    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    monkeypatch.setattr(pdf_text, "MAX_PDF_BYTES", 50_000)
    with pytest.raises(ValueError, match="PDF page content stream exceeds size limit"):
        handoff.pdf_cover_pages(bomb_pdf, limit=3)


def test_extract_pdf_pages_discards_non_letter_scanned_noise_after_budget_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    noise_pdf = _make_pdf(
        [_text_stream("... ---"), _text_stream("12"), _text_stream("Revenue 100")]
    )
    form_noises = [
        make_form(FORM_ONLY, b"BT /F1 12 Tf 72 600 Td (" + tok + b") Tj ET")
        for tok in (b"... ---", b"12")
    ]
    assert pdf_text.has_usable_page_text("Revenue 100") is True
    assert pdf_text.has_usable_page_text("2024   2023\n1,234   1,100") is True
    for blank in (
        "",
        "   ",
        "... ---",
        "12",
        "12\n13",
        "---   ---",
        "2024   2023\n\n1,234   1,100",
    ):
        assert pdf_text.has_usable_page_text(blank) is False

    has_pdfium = pdf_text._load_pypdfium2() is not None
    if has_pdfium:
        assert extract_pdf_pages(noise_pdf, markdown=False) == ["", "", "Revenue 100"]
        assert extract_pdf_pages(noise_pdf, markdown=True) == ["", "", "Revenue 100"]
        for raw in form_noises:
            assert extract_pdf_pages(raw, markdown=False) == [""]
            assert extract_pdf_pages(raw, markdown=True) == [""]

    with monkeypatch.context() as mp:
        mp.setattr(pdf_text, "_load_pypdfium2", lambda: None)
        assert extract_pdf_pages(noise_pdf, markdown=False) == ["", "", "Revenue 100"]
        assert extract_pdf_pages(noise_pdf, markdown=True) == ["", "", "Revenue 100"]
        for raw in form_noises:
            assert extract_pdf_pages(raw, markdown=False) == [""]
            assert extract_pdf_pages(raw, markdown=True) == [""]

    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 5)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        extract_pdf_pages(_make_pdf([_text_stream("1234567890")]))
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        handoff.pdf_cover_pages(_make_pdf([_text_stream("1234567890")]), limit=3)


def test_numeric_only_table_parity_across_backends_and_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert pdf_text.has_usable_page_text("100 200") is False
    assert lines_to_markdown("100 200") == "100 200"

    numeric_table_pdf = _make_pdf(
        [
            (
                b"BT /F1 12 Tf 72 700 Td (2024   2023   2022) Tj "
                b"0 -20 Td (1,234   1,100   980) Tj "
                b"0 -20 Td (500   450   400) Tj ET"
            )
        ]
    )
    two_row_3col_pdf = _make_pdf(
        [b"BT /F1 12 Tf 72 700 Td (2024   2023   2022) Tj 0 -20 Td (1,234   1,100   980) Tj ET"]
    )
    two_col_inline_pdf = _make_pdf(
        [b"BT /F1 12 Tf 72 700 Td (2024   2023) Tj 0 -20 Td (1,234   1,100) Tj ET"]
    )
    two_col_positioned_pdf = _make_pdf(
        [
            (
                b"BT /F1 12 Tf 72 700 Td (2024) Tj 200 0 Td (2023) Tj "
                b"-200 -20 Td (1,234) Tj 200 0 Td (1,100) Tj ET"
            )
        ]
    )
    form_numeric_table_pdf = make_form(
        FORM_ONLY,
        (
            b"BT /F1 12 Tf 72 700 Td (2024   2023   2022) Tj "
            b"0 -20 Td (1,234   1,100   980) Tj "
            b"0 -20 Td (500   450   400) Tj ET"
        ),
    )
    page_marker_pdf = _make_pdf([_text_stream("12")])

    cases = (
        ("numeric_table", numeric_table_pdf, ("| 2024 | 2023 | 2022 |", "| 500 | 450 | 400 |")),
        ("two_row_3col", two_row_3col_pdf, ("| 2024 | 2023 | 2022 |", "| 1,234 | 1,100 | 980 |")),
        ("two_col_inline", two_col_inline_pdf, ("| 2024 | 2023 |", "| 1,234 | 1,100 |")),
        ("two_col_positioned", two_col_positioned_pdf, ("| 2024 | 2023 |", "| 1,234 | 1,100 |")),
        (
            "form_numeric_table",
            form_numeric_table_pdf,
            ("| 2024 | 2023 | 2022 |", "| 500 | 450 | 400 |"),
        ),
    )

    has_pdfium = pdf_text._load_pypdfium2() is not None
    pdfium_outputs: dict[str, list[str]] = {}
    if has_pdfium:
        for name, raw_pdf, _ in cases:
            pdfium_outputs[name] = extract_pdf_pages(raw_pdf, markdown=True)

    pypdf_outputs: dict[str, list[str]] = {}
    with monkeypatch.context() as mp:
        mp.setattr(pdf_text, "_load_pypdfium2", lambda: None)
        for name, raw_pdf, _ in cases:
            pypdf_outputs[name] = extract_pdf_pages(raw_pdf, markdown=True)

    for name, _, expected_rows in cases:
        assert pypdf_outputs[name] and pypdf_outputs[name][0]
        for row in expected_rows:
            assert row in pypdf_outputs[name][0]
        if has_pdfium:
            assert pdfium_outputs[name] == pypdf_outputs[name]

    context_path = tmp_path / "context.json"
    ctx_src = Path(__file__).resolve().parents[1] / "cases/cpdr-context-cutoff/context.json"
    context_path.write_text(ctx_src.read_text())

    for name, raw_pdf, _ in cases:
        case_dir = tmp_path / name
        case_dir.mkdir()
        (case_dir / f"{name}.pdf").write_bytes(raw_pdf)
        monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
        reading = read_documents(case_dir)
        monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
        prepared = prepare(
            context_path, case_dir, tmp_path / f"out_{name}", config="sol-medium", cap="25"
        )
        assert len(reading.documents) == 1
        assert reading.documents == prepared.documents

    marker_dir = tmp_path / "marker"
    marker_dir.mkdir()
    (marker_dir / "page_marker.pdf").write_bytes(page_marker_pdf)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    with pytest.raises(LaunchRefused, match="no extractable text"):
        read_documents(marker_dir)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    with pytest.raises(LaunchRefused, match="no extractable text"):
        prepare(context_path, marker_dir, tmp_path / "out_marker", config="sol-medium", cap="25")


def test_is_pypdf_encryption_error_rejects_eff_false_positives() -> None:
    assert (
        pdf_text.is_pypdf_encryption_error(
            NotImplementedError("Unsupported filter /EffectiveDecode")
        )
        is False
    )
    assert (
        pdf_text.is_pypdf_encryption_error(NotImplementedError("Unsupported filter /CoeffFilter"))
        is False
    )
    assert (
        pdf_text.is_pypdf_encryption_error(NotImplementedError("EFF Method /Foo NOT supported!"))
        is True
    )


def test_lines_to_markdown_early_in_loop_abort_and_exact_table_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orig_split = pdf_text._split_table_cells
    for row in ("A" * 5_000 + "\t1", "A" * 5_000 + "\tB"):
        big_table = "\n".join(row for _ in range(9_999))
        seen = 0

        def counting_split(line: str) -> list[str] | None:
            nonlocal seen
            seen += 1
            return orig_split(line)

        monkeypatch.setattr(pdf_text, "_split_table_cells", counting_split)
        with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
            lines_to_markdown(big_table, max_chars=1_000)
        assert seen < 50

    monkeypatch.setattr(pdf_text, "_split_table_cells", orig_split)
    samples = (
        "a\t1\nb\t2",
        "a          1\nb          2",
        "a\tB\nc\tD",
        "a          B\nc          D",
    )
    for sample in samples:
        rendered = lines_to_markdown(sample, max_chars=None)
        assert lines_to_markdown(sample, max_chars=len(rendered)) == rendered
        with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
            lines_to_markdown(sample, max_chars=len(rendered) - 1)


# --- 8. OCR of a page that is mostly an image beside a little text --------------------------------

FOOTER = "Annual Report 2025 | Group structure | 146"


def _image_page_pdf(
    pixels: bytes, width: int, height: int, *, text: str | None = FOOTER, lines: int = 1
) -> bytes:
    """One letter page: a grey image drawn across most of it, plus `text` as real text repeated
    on `lines` lines (a footer when 1)."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    image = DecodedStreamObject()
    image.set_data(pixels)
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(width),
            NameObject("/Height"): NumberObject(height),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    drawn = 540 * height // width
    stream = f"q 540 0 0 {drawn} 36 {760 - drawn} cm /Im0 Do Q ".encode("ascii")
    if text is not None:
        stream += b" ".join(_text_stream(text, y=30 + 12 * i) for i in range(lines))
    content = DecodedStreamObject()
    content.set_data(stream)
    page[NameObject("/Contents")] = writer._add_object(content)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            NameObject("/XObject"): DictionaryObject(
                {NameObject("/Im0"): writer._add_object(image.flate_encode())}
            ),
        }
    )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _blank_image_pdf(width: int, height: int, **kwargs: Any) -> bytes:
    return _image_page_pdf(b"\xff" * (width * height), width, height, **kwargs)


def _digest(raw: bytes) -> str:
    return hashlib.sha256(preparation.pdf_content(raw).model_dump_json().encode()).hexdigest()


# Pages that are not mostly an image must give the same bytes as before the image rule. The
# expected digests were recorded from `pdf_content` on origin/main f473cea, before the change.
UNCHANGED = {
    "text page with a large image": (
        lambda: _blank_image_pdf(600, 500, text="Revenue rose 4,275.5 in 2025", lines=12),
        "86ba8ba8585a2870d6c4f7dc3bb6bef47942ae1e43cb49f48335adfdcdf967ab",
    ),
    "footer page with a small image (a logo)": (
        lambda: _blank_image_pdf(499, 500),
        "151382588589d423cee07e7eaa961dc1d3471254f62e2d893924be0c533ce236",
    ),
    "footer page with no image": (
        lambda: _make_pdf([_text_stream(FOOTER)]),
        "151382588589d423cee07e7eaa961dc1d3471254f62e2d893924be0c533ce236",
    ),
}


@pytest.mark.parametrize("case", sorted(UNCHANGED))
def test_page_that_is_not_mostly_an_image_is_byte_identical(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object) -> str:
        raise AssertionError("OCR must not run on this page")

    monkeypatch.setattr(preparation.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    monkeypatch.setattr(preparation, "_ocr_page", refuse)
    make, expected = UNCHANGED[case]
    assert _digest(make()) == expected


def _mock_ocr(monkeypatch: pytest.MonkeyPatch, result: str | Exception) -> list[int]:
    calls: list[int] = []

    def ocr_page(source: Path, number: int, dpi: int) -> str:
        calls.append(number)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(preparation.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    monkeypatch.setattr(preparation, "_tesseract_version", lambda: "5.5.0")
    monkeypatch.setattr(preparation, "_ocr_page", ocr_page)
    return calls


def _layout(raw: bytes) -> str:
    """The page's own text as pypdf's layout mode reads it, independent of `pdf_content`."""
    with pypdf_reader_context():
        page = PdfReader(io.BytesIO(raw)).pages[0]
    return page.extract_text(extraction_mode="layout", layout_mode_strip_rotated=False)


CHART_OCR = "Holdco Limited\n  100%\nOpco GmbH 75%   Finco S.A. 100%\n"


def test_image_page_with_a_footer_gets_ocr_text_after_its_own_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _blank_image_pdf(1000, 700)
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    result = preparation.pdf_content(raw)

    own = _layout(raw)
    assert FOOTER in own
    assert calls == [1]
    assert result.spans[0].text == (
        own
        + "\n\n[OCR text: read from the image on this page; verify against the original]\n"
        + CHART_OCR
    )
    assert result.coverage[0].status == "retained"
    assert result.coverage[0].limitation == (
        "OCR text added after the page's own text: the page is mostly an image with little "
        "text, and a chart or diagram there may be read incompletely (tesseract 5.5.0); "
        "verify against the original"
    )
    assert result.ocr_version == "5.5.0"
    assert result.limitations[0].endswith(
        "OCR (tesseract 5.5.0) added text to 1 page(s) that are mostly an image: page:1."
    )
    # A unit on this page composes only when its arithmetic check passed (CP1H-R23.23).
    pack = SimpleNamespace(sources=[SimpleNamespace(source_id="ar", coverage=result.coverage)])
    assert financial_workflow._ocr_pages(pack, {"ar"}) == {("ar", "page:1")}


IMAGE_PAGE_GAP = (
    "The page is mostly an image with little text: a chart or diagram there may be missing "
    "from the text; check the original"
)


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        ("  \n\x0c", "OCR found no text"),
        (
            subprocess.CalledProcessError(1, ["tesseract"]),
            "OCR failed: CalledProcessError",
        ),
    ],
)
def test_image_page_keeps_its_own_text_and_a_limitation_when_ocr_adds_nothing(
    result: str | Exception, reason: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = _blank_image_pdf(1000, 700)
    calls = _mock_ocr(monkeypatch, result)
    extraction = preparation.pdf_content(raw)

    assert calls == [1]
    assert extraction.spans[0].text == _layout(raw)
    assert extraction.coverage[0].status == "retained"
    assert extraction.coverage[0].limitation == f"{IMAGE_PAGE_GAP}; {reason}"
    assert extraction.ocr_version is None
    assert extraction.limitations[0].endswith("No OCR performed.")


def test_image_page_limitation_when_ocr_is_unavailable_or_capped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _blank_image_pdf(1000, 700)
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    missing = preparation.pdf_content(raw)
    assert missing.spans[0].text == _layout(raw)
    assert missing.coverage[0].limitation == (
        f"{IMAGE_PAGE_GAP}; OCR unavailable: pdftoppm or tesseract not found"
    )

    calls = _mock_ocr(monkeypatch, CHART_OCR)
    monkeypatch.setattr(preparation, "OCR_PAGE_CAP", 0)
    capped = preparation.pdf_content(raw)
    assert calls == []
    assert capped.coverage[0].limitation == f"{IMAGE_PAGE_GAP}; OCR page cap reached"


@pytest.mark.parametrize(("lines", "ocr"), [(19, True), (20, False)])
def test_image_page_text_limit_is_fewer_than_200_visible_characters(
    lines: int, ocr: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = _blank_image_pdf(500, 500, text="ABCDEFGHIJ", lines=lines)  # 10 characters a line
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    preparation.pdf_content(raw)
    assert calls == ([1] if ocr else [])


def test_image_inside_a_form_xobject_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _blank_image_pdf(1000, 700)
    with pypdf_reader_context():
        reader = PdfReader(io.BytesIO(raw))
    writer = PdfWriter(clone_from=reader)
    page = writer.pages[0]
    resources = page["/Resources"]
    image = resources["/XObject"]["/Im0"]
    form = DecodedStreamObject()
    form.set_data(b"q 540 0 0 378 36 382 cm /Im0 Do Q")
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject([NumberObject(v) for v in (0, 0, 612, 792)]),
            NameObject("/Resources"): DictionaryObject(
                {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): image})}
            ),
        }
    )
    resources[NameObject("/XObject")] = DictionaryObject(
        {NameObject("/Fm0"): writer._add_object(form)}
    )
    content = page.get_contents()
    assert content is not None
    page.replace_contents(
        DecodedStreamObject.initialize_from_dictionary(
            {"__streamdata__": content.get_data().replace(b"/Im0 Do", b"/Fm0 Do")}
        )
    )
    out = io.BytesIO()
    writer.write(out)
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    preparation.pdf_content(out.getvalue())
    assert calls == [1]


def test_image_page_flags_a_percentage_above_100_and_keeps_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A chart's 100% has been read as 400%: the figure stays, the limitation warns."""
    raw = _blank_image_pdf(1000, 700)
    misread = "Holdco Limited\nOpco GmbH 400%   Finco S.A. 100.0 %\n"
    _mock_ocr(monkeypatch, misread)
    result = preparation.pdf_content(raw)
    assert result.spans[0].text.endswith(misread)
    assert (result.coverage[0].limitation or "").endswith(
        "verify against the original; numeric OCR warning (percent-over-100)"
    )

    _mock_ocr(monkeypatch, CHART_OCR)  # 100% and 75% only
    assert "numeric OCR warning" not in (preparation.pdf_content(raw).coverage[0].limitation or "")


def _form(draws: bytes, resources: DictionaryObject) -> DecodedStreamObject:
    form = DecodedStreamObject()
    form.set_data(draws)
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject([NumberObject(v) for v in (0, 0, 612, 792)]),
            NameObject("/Resources"): resources,
        }
    )
    return form


def test_image_search_visits_each_form_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """12 forms, each drawing all 12 through one shared resources dictionary: the search must
    not walk every path (about 12 ** 5 visits)."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    resources = DictionaryObject()
    shared = writer._add_object(resources)
    names = [f"/Fm{i}" for i in range(12)]
    draws = " ".join(f"{name} Do" for name in names).encode("ascii")
    forms = DictionaryObject(
        {NameObject(name): writer._add_object(_form(draws, shared)) for name in names}
    )
    resources[NameObject("/XObject")] = forms
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    resources[NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    page[NameObject("/Resources")] = shared
    content = DecodedStreamObject()
    content.set_data(draws + b" " + _text_stream(FOOTER))
    page[NameObject("/Contents")] = writer._add_object(content)
    out = io.BytesIO()
    writer.write(out)

    visits = 0
    search = preparation._largest_image

    def counting(*args: Any) -> int:
        nonlocal visits
        visits += 1
        return search(*args)

    monkeypatch.setattr(preparation, "_largest_image", counting)
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    preparation.pdf_content(out.getvalue())
    assert calls == []
    assert visits <= 13


def test_large_image_the_page_does_not_draw_does_not_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Producers share one resources dictionary across pages: a divider page lists the chart
    image of another page but draws only its footer."""
    raw = _blank_image_pdf(1000, 700)
    with pypdf_reader_context():
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(raw)))
    page = writer.pages[0]
    page.replace_contents(
        DecodedStreamObject.initialize_from_dictionary(
            {"__streamdata__": _text_stream(FOOTER, y=30)}
        )
    )
    out = io.BytesIO()
    writer.write(out)
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    result = preparation.pdf_content(out.getvalue())
    assert calls == []
    assert result.coverage[0].limitation is None


def test_malformed_image_size_does_not_hide_a_valid_large_image(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _blank_image_pdf(1000, 700)
    with pypdf_reader_context():
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(raw)))
    page = writer.pages[0]
    bad = DecodedStreamObject()
    bad.set_data(b"\xff")
    bad.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NameObject("/Wide"),
            NameObject("/Height"): NumberObject(1),
        }
    )
    xobjects = page["/Resources"]["/XObject"]
    xobjects[NameObject("/Bad")] = writer._add_object(bad)
    content = page.get_contents()
    assert content is not None
    page.replace_contents(
        DecodedStreamObject.initialize_from_dictionary(
            {"__streamdata__": b"q 1 0 0 1 0 0 cm /Bad Do Q " + content.get_data()}
        )
    )
    out = io.BytesIO()
    writer.write(out)
    calls = _mock_ocr(monkeypatch, CHART_OCR)
    preparation.pdf_content(out.getvalue())
    assert calls == [1]


def _raster(tmp_path: Path, lines: list[str]) -> tuple[bytes, int, int]:
    """Words and numbers drawn as pixels: a text PDF rendered to an 8-bit grey PGM."""
    stream = b" ".join(
        f"BT /F1 28 Tf 72 {700 - 60 * i} Td ({line}) Tj ET".encode("latin-1")
        for i, line in enumerate(lines)
    )
    (tmp_path / "chart.pdf").write_bytes(_make_pdf([stream]))
    subprocess.run(
        ["pdftoppm", "-r", "100", "-gray", "-singlefile"]
        + [str(tmp_path / "chart.pdf"), str(tmp_path / "chart")],
        check=True,
        timeout=60,
    )
    data = (tmp_path / "chart.pgm").read_bytes()
    magic, width, height, depth, pixels = data.split(maxsplit=4)
    assert (magic, depth) == (b"P5", b"255")
    return pixels, int(width), int(height)


@pytest.mark.skipif(
    not (shutil.which("pdftoppm") and shutil.which("tesseract")),
    reason="pdftoppm and tesseract are needed to OCR a real image",
)
def test_real_ocr_reads_an_image_page_that_has_a_footer(tmp_path: Path) -> None:
    pixels, width, height = _raster(
        tmp_path, ["Holdco Limited", "100% Opco GmbH", "75% Finco Ltd 2025"]
    )
    raw = _image_page_pdf(pixels, width, height)
    result = preparation.pdf_content(raw)

    text = result.spans[0].text
    own, marker, ocr = text.partition(
        "\n\n[OCR text: read from the image on this page; verify against the original]\n"
    )
    assert own == _layout(raw)
    assert marker
    for word in ("Holdco", "Opco", "Finco", "100%", "75%", "2025"):
        assert word in ocr
    assert result.coverage[0].status == "retained"
    assert (result.coverage[0].limitation or "").startswith(preparation.OCR_ADDED_MARK)
    assert result.ocr_version


def test_pypdf_path_change_between_imports_does_not_break_reader(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(_make_pdf([_text_stream("Revenue 100")]))
    out_json = tmp_path / "extract.json"
    repo_root = Path(__file__).resolve().parents[1]

    script = textwrap.dedent("""\
        import importlib
        import io
        import json
        import logging
        import shutil
        import sys
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path

        pdf_arg, root_arg, out_arg = sys.argv[1:4]
        shutil.which = (
            lambda cmd, *_a, **_kw: "/fake/bin/jbig2dec" if cmd == "jbig2dec" else None
        )
        import pypdf._configuration

        shutil.which = lambda *_a, **_kw: None
        import pypdf
        import pypdf.errors
        import pypdf.filters

        importlib.reload(pypdf.filters)
        raw = Path(pdf_arg).read_bytes()

        def _assert_bare_reader_raises_legacy() -> None:
            try:
                pypdf.PdfReader(io.BytesIO(raw))
            except pypdf.errors.DeprecationError as exc:
                assert "JBIG2DEC_BINARY" in str(exc), str(exc)
            else:
                raise AssertionError("expected DeprecationError for JBIG2DEC_BINARY")

        _assert_bare_reader_raises_legacy()

        sys.path.insert(0, str(Path(root_arg) / "src"))
        sys.path.insert(0, str(Path(root_arg)))
        from deploy_vii import pdf_text, preparation, second_reading
        from deploy_workflow.model import handoff
        from deploy_workflow.research import pdf_extract
        from tools import ocr_benchmark, ocr_benchmark_converters

        records: list[logging.LogRecord] = []

        class _WarnHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(record)

        handler = _WarnHandler(level=logging.WARNING)
        preparation.LOGGER.addHandler(handler)
        try:
            assert "Revenue 100" in preparation.pdf_content(raw).spans[0].text
            assert preparation.ocr_pdf_pages(raw, ["x"]) == ["x"]
        finally:
            preparation.LOGGER.removeHandler(handler)
        assert records == []

        dpis = second_reading._dpis(raw)
        assert len(dpis) == 1 and isinstance(dpis[0], int) and dpis[0] > 0
        assert "Revenue 100" in pdf_text._extract_with_pypdf(raw)[0]
        with ThreadPoolExecutor(max_workers=1) as pool:
            res_pages = pool.submit(pdf_text._extract_with_pypdf, raw).result()
            assert "Revenue 100" in res_pages[0]
        assert "Revenue 100" in handoff._read_pypdf_cover(raw, 1)[0]
        out_path = Path(out_arg)
        assert pdf_extract._extract_with_pypdf(Path(pdf_arg), out_path, 10, 100000, 10**9) == 0
        assert "Revenue 100" in json.loads(out_path.read_text(encoding="utf-8"))["text"]
        bench_res = ocr_benchmark_converters._run_pypdf_baseline(Path(pdf_arg), 0.0)
        assert bench_res.error is None and "Revenue 100" in bench_res.pages[0]
        p1 = ocr_benchmark.verify_priority1_pdf(Path(pdf_arg))
        assert p1["byte_mismatches"] == 0
        _assert_bare_reader_raises_legacy()
    """)
    proc = subprocess.run(
        [sys.executable, "-c", script, str(pdf_path), str(repo_root), str(out_json)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


class _FakePdfiumTextPage:
    def __init__(self, text: str) -> None:
        self._text = text

    def get_text_bounded(self) -> str:
        return self._text

    def close(self) -> None:
        return None


class _FakePdfiumPage:
    def __init__(self, text: str, size: tuple[float, float]) -> None:
        self._text = text
        self._size = size

    def get_textpage(self) -> _FakePdfiumTextPage:
        return _FakePdfiumTextPage(self._text)

    def get_size(self) -> tuple[float, float]:
        return self._size

    def close(self) -> None:
        return None


class _FakePdfiumDoc:
    raw = object()

    def __init__(self, pages: list[tuple[str, tuple[float, float]]]) -> None:
        self._pages = pages

    def __len__(self) -> int:
        return len(self._pages)

    def __getitem__(self, index: int) -> _FakePdfiumPage:
        text, size = self._pages[index]
        return _FakePdfiumPage(text, size)

    def close(self) -> None:
        return None


def _fake_pdfium_mod(pages: list[tuple[str, tuple[float, float]]]) -> Any:
    return SimpleNamespace(
        PdfiumError=RuntimeError,
        PdfDocument=lambda _raw: _FakePdfiumDoc(pages),
    )


def test_pdfium_doc_permissions_fail_closed_and_allow_copy_bit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain_pdf = _make_pdf([_text_stream("Owner copy ok")])
    fake_mod = _fake_pdfium_mod([("Owner copy ok", (612.0, 792.0))])

    for bad_raw in (
        type("NoPermsAttr", (), {"FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: 6)})(),
        *(
            type(
                "BadPerms",
                (),
                {
                    "FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: 6),
                    "FPDF_GetDocPermissions": staticmethod(lambda _, v=bad_perm: v),
                },
            )()
            for bad_perm in (None, True, False, -1, 0, 0x04)
        ),
    ):
        monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda r=bad_raw: (fake_mod, r))
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            extract_pdf_pages(plain_pdf)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            pdf_text.extract_pdf_cover_pages(plain_pdf, limit=3)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            pdf_text.extract_pdf_page_sizes(plain_pdf)
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            pdf_text.extract_pdf_pages_and_sizes(plain_pdf)

    good_raw = type(
        "GoodPerms",
        (),
        {
            "FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: 6),
            "FPDF_GetDocPermissions": staticmethod(lambda _: pdf_text.PDF_COPY_PERMISSION_BIT),
        },
    )()
    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: (fake_mod, good_raw))
    assert extract_pdf_pages(plain_pdf) == ["Owner copy ok"]
    assert pdf_text.extract_pdf_cover_pages(plain_pdf, limit=3) == ["Owner copy ok"]
    assert pdf_text.extract_pdf_page_sizes(plain_pdf) == [(612.0, 792.0)]
    assert pdf_text.extract_pdf_pages_and_sizes(plain_pdf) == (
        ["Owner copy ok"],
        [(612.0, 792.0)],
    )


def test_check_pypdf_encryption_fail_closed_and_pypdfium2_encryption_fallbacks(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    for res, valid, bad_perms in (
        (PasswordType.USER_PASSWORD, True, None),
        (PasswordType.USER_PASSWORD, True, True),
        (PasswordType.USER_PASSWORD, True, False),
        (PasswordType.USER_PASSWORD, True, 0x04),
        (PasswordType.USER_PASSWORD, False, UserAccessPermissions.EXTRACT),
        (PasswordType.USER_PASSWORD, None, UserAccessPermissions.EXTRACT),
        (PasswordType.OWNER_PASSWORD, True, UserAccessPermissions.EXTRACT),
        (PasswordType.NOT_DECRYPTED, True, UserAccessPermissions.EXTRACT),
    ):
        bad_reader = SimpleNamespace(
            is_encrypted=True,
            decrypt=lambda _pw, r=res: r,
            are_permissions_valid=valid,
            user_access_permissions=bad_perms,
        )
        with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
            pdf_text.check_pypdf_encryption(bad_reader)
    ok_reader = SimpleNamespace(
        is_encrypted=True,
        decrypt=lambda _pw: PasswordType.USER_PASSWORD,
        are_permissions_valid=True,
        user_access_permissions=UserAccessPermissions.EXTRACT,
    )
    pdf_text.check_pypdf_encryption(ok_reader)

    fake_mod = _fake_pdfium_mod([("Page 1 text", (612.0, 792.0)), ("", (1224.0, 1584.0))])
    good_raw = type(
        "GoodPerms",
        (),
        {
            "FPDF_GetSecurityHandlerRevision": staticmethod(lambda _: 6),
            "FPDF_GetDocPermissions": staticmethod(lambda _: pdf_text.PDF_COPY_PERMISSION_BIT),
        },
    )()
    monkeypatch.setattr(pdf_text, "_load_pypdfium2", lambda: (fake_mod, good_raw))

    def raise_aes(*_args: object, **_kwargs: object) -> object:
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")

    monkeypatch.setattr("pypdf.PdfReader", raise_aes)
    monkeypatch.setattr(preparation, "PdfReader", raise_aes)
    monkeypatch.setattr(second_reading, "PdfReader", raise_aes)
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    _mock_ocr(monkeypatch, "OCR Revenue 2025\n")

    sample = b"%PDF-1.7\nfake-aes"
    assert handoff.pdf_cover_pages(sample, limit=1) == ["Page 1 text"]
    assert second_reading._dpis(sample) == [300, 150]

    extraction = preparation.pdf_content(sample)
    assert extraction.spans[0].text == "Page 1 text"
    assert "OCR Revenue 2025" in extraction.spans[1].text
    assert any("pypdfium2 encryption fallback" in note for note in extraction.limitations)

    ocr_pages = preparation.ocr_pdf_pages(sample, ["Page 1 text", ""])
    assert ocr_pages[0] == "Page 1 text"
    assert "OCR Revenue 2025" in ocr_pages[1]

    # Length mismatch between fallback sizes and input pages preserves warning-and-skip.
    with caplog.at_level(logging.WARNING, logger=preparation.LOGGER.name):
        assert preparation.ocr_pdf_pages(sample, [""]) == [""]
    assert "OCR fallback skipped" in caplog.text

    # Low-1: page-level DependencyError inside _pdf_pages also triggers pypdfium2 fallback.
    class _PageAesReader:
        is_encrypted = True
        decrypt = staticmethod(lambda _pw: PasswordType.USER_PASSWORD)
        are_permissions_valid = True
        user_access_permissions = UserAccessPermissions.EXTRACT

        @staticmethod
        def _boom() -> object:
            raise DependencyError("AES")

        pages = (SimpleNamespace(get_contents=_boom),)

    monkeypatch.setattr(preparation, "PdfReader", lambda *_a, **_kw: _PageAesReader())
    assert preparation.pdf_content(sample).spans[0].text == "Page 1 text"

    # M-2: unencrypted PDF with /Filter /Crypt does not fall back to pypdfium2.
    class _UnencryptedCryptReader:
        is_encrypted = False

        @staticmethod
        def _crypt_boom() -> object:
            raise NotImplementedError("Unsupported filter /Crypt")

        pages = (SimpleNamespace(get_contents=_crypt_boom),)

    monkeypatch.setattr("pypdf.PdfReader", lambda *_a, **_kw: _UnencryptedCryptReader())
    monkeypatch.setattr(preparation, "PdfReader", lambda *_a, **_kw: _UnencryptedCryptReader())
    monkeypatch.setattr(handoff, "_PAGE_TEXT", OrderedDict())
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        handoff.pdf_cover_pages(sample, limit=1)
    with pytest.raises(ValueError, match=ENCRYPTED_PDF_ERROR):
        preparation.pdf_content(sample)

    # Low-2: oversized pages raise MAX_PDF_TEXT_CHARS even before _ocr_pdf_targets / early return.
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 5)
    with pytest.raises(ValueError, match="extracted PDF text exceeds limit"):
        preparation.ocr_pdf_pages(sample, ["Revenue 1234567890"])


def test_dpi_from_size_handles_negative_zero_and_non_finite_values() -> None:
    assert preparation._dpi_from_size(-612.0, -792.0) == 300
    assert preparation._dpi_from_size(0.0, 0.0) == 300
    assert preparation._dpi_from_size(float("nan"), 792.0) == 300
    assert preparation._dpi_from_size(612.0, float("inf")) == 300
    assert preparation._dpi_from_size(500_000.0, 500_000.0) == 1
    assert preparation._dpi_from_size(10**400, 792) == 300
    assert preparation._dpi_from_size(2000.0, 1000.0) < 300
