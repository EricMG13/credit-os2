"""ENGINE-Q-012: the prepared-pack PDF reader obeys the page and text limits of `pdf_text`."""

from __future__ import annotations

import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from deploy_vii import pdf_text, preparation

PAGE_TEXT = "ABCDEFGHIJ"  # 10 characters per page, as the reader returns it


def make_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/F1"): DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
        }
    )
    for _ in range(pages):
        page = writer.add_blank_page(612, 792)
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 700 Td ({PAGE_TEXT}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): font})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_page_limit_refuses_one_over_and_accepts_the_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", 3)
    with pytest.raises(ValueError, match="page limit"):
        preparation.pdf_content(make_pdf(4))
    assert len(preparation.pdf_content(make_pdf(3)).spans) == 3


def test_text_limit_refuses_over_and_accepts_exactly_within(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = make_pdf(3)  # 3 pages x 10 characters = 30
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 30)
    assert len(preparation.pdf_content(raw).spans) == 3
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 29)
    with pytest.raises(ValueError, match="text exceeds limit"):
        preparation.pdf_content(raw)


@pytest.mark.parametrize(
    ("attribute", "value", "reason"),
    [
        ("MAX_PDF_PAGES", 2, "PDF exceeds page limit (2)"),
        ("MAX_PDF_TEXT_CHARS", 29, "extracted PDF text exceeds limit"),
    ],
)
def test_prepare_source_blocks_an_over_limit_pdf_with_a_reason(
    monkeypatch: pytest.MonkeyPatch, attribute: str, value: int, reason: str
) -> None:
    monkeypatch.setattr(pdf_text, attribute, value)
    request = preparation.SourceRequest(
        source_id="s1", path="big.pdf", media_type="application/pdf"
    )
    source = preparation.prepare_source(request, make_pdf(3))
    assert source.status == "unreadable"
    assert source.extraction_status == "blocked"
    assert source.spans == ()
    assert source.limitation is not None
    assert source.limitation.startswith(preparation.PREPARE_FAILED + "ValueError): ")
    assert source.limitation.endswith(reason)


def test_normal_pdf_pages_are_unchanged() -> None:
    extraction = preparation.pdf_content(make_pdf(3))
    assert [(s.locator, s.text) for s in extraction.spans] == [
        ("page:1", PAGE_TEXT),
        ("page:2", PAGE_TEXT),
        ("page:3", PAGE_TEXT),
    ]
    assert [c.status for c in extraction.coverage] == ["retained"] * 3


def test_whitespace_only_pages_respect_text_char_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_text, "MAX_PDF_TEXT_CHARS", 25)
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    monkeypatch.setattr(preparation, "pdf_page_text", lambda _page: (" " * 20, None))
    with pytest.raises(ValueError, match="text exceeds limit"):
        preparation.pdf_content(make_pdf(2))


def test_page_limit_checked_before_iterating_reader_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _UniteratedPages:
        def __len__(self) -> int:
            return 4

        def __iter__(self) -> object:
            raise AssertionError("reader.pages must not be materialized past MAX_PDF_PAGES")

    class _FakeReader:
        is_encrypted = False
        pages = _UniteratedPages()

    monkeypatch.setattr(pdf_text, "MAX_PDF_PAGES", 3)
    monkeypatch.setattr(preparation, "PdfReader", lambda *_a, **_kw: _FakeReader())
    with pytest.raises(ValueError, match=r"PDF exceeds page limit \(3\)"):
        preparation.pdf_content(b"%PDF-1.4")
