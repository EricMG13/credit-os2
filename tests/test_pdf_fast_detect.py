"""Fast PDF cover detection, single-pass pdf_page_text, and Markdown cover classification."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, cast

import pytest
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
)

from deploy_vii.pdf_text import pypdf_reader_context
from deploy_vii.preparation import APPENDED, _has_form_xobject, pdf_content, pdf_page_text
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import LaunchRefused, prepare, read_documents
from deploy_workflow.run_expectations import guess_kind


def _make_font(writer: PdfWriter) -> DictionaryObject:
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    return DictionaryObject({NameObject("/F1"): font})


def _make_form_xobject(writer: PdfWriter, fonts: DictionaryObject, stream_data: bytes) -> Any:
    form = DecodedStreamObject()
    form.set_data(stream_data)
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject([FloatObject(v) for v in (0, 0, 612, 792)]),
            NameObject("/Resources"): DictionaryObject({NameObject("/Font"): fonts}),
        }
    )
    return writer._add_object(form)


def _make_image_xobject(writer: PdfWriter) -> Any:
    image = DecodedStreamObject()
    image.set_data(b"\x00")
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
        }
    )
    return writer._add_object(image)


def _make_pdf(
    page_contents: list[bytes],
    *,
    with_form: bool = False,
    with_image_only: bool = False,
    inherit_resources: bool = False,
) -> bytes:
    writer = PdfWriter()
    fonts = _make_font(writer)
    xobjects: dict[NameObject, Any] = {}
    if with_form:
        xobjects[NameObject("/Fm0")] = _make_form_xobject(
            writer, fonts, b"BT /F1 12 Tf 72 600 Td (Form revenue 4,275.5) Tj ET"
        )
    if with_image_only:
        xobjects[NameObject("/Im0")] = _make_image_xobject(writer)

    resources = DictionaryObject({NameObject("/Font"): fonts})
    if xobjects:
        resources[NameObject("/XObject")] = DictionaryObject(xobjects)

    for raw_stream in page_contents:
        page = writer.add_blank_page(612, 792)
        if raw_stream:
            content = DecodedStreamObject()
            content.set_data(raw_stream)
            page[NameObject("/Contents")] = writer._add_object(content)
        if not inherit_resources:
            page[NameObject("/Resources")] = resources

    if inherit_resources:
        pages_root = writer._pages.get_object()
        pages_root[NameObject("/Resources")] = writer._add_object(resources)
        for page in writer.pages:
            page.pop(NameObject("/Resources"), None)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _text_stream(text: str) -> bytes:
    return f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode()


# --- 1. _has_form_xobject & single-pass pdf_page_text -------------------------------------------


def test_plain_page_without_xobjects_runs_single_extract_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream("Page heading 2026")])
    with pypdf_reader_context():
        page = PdfReader(io.BytesIO(raw)).pages[0]
    assert _has_form_xobject(page) is False

    calls: list[dict[str, Any]] = []
    real_extract = page.extract_text

    def spy_extract(*args: Any, **kwargs: Any) -> str:
        calls.append({"args": args, "kwargs": kwargs})
        return real_extract(*args, **kwargs)

    monkeypatch.setattr(page, "extract_text", spy_extract)
    text, note = pdf_page_text(page)
    assert "Page heading 2026" in text
    assert note is None
    assert len(calls) == 1
    assert calls[0]["kwargs"].get("extraction_mode") == "layout"


def test_direct_form_xobject_triggers_two_pass_and_appends_text() -> None:
    raw = _make_pdf(
        [b"BT /F1 12 Tf 72 700 Td (Page heading 2026) Tj ET q /Fm0 Do Q"],
        with_form=True,
    )
    with pypdf_reader_context():
        page = PdfReader(io.BytesIO(raw)).pages[0]
    assert _has_form_xobject(page) is True
    result = pdf_content(raw)
    assert "Page heading 2026" in result.spans[0].text
    assert "Form revenue 4,275.5" in result.spans[0].text
    assert result.coverage[0].limitation == APPENDED


def test_inherited_resources_with_form_xobject_is_detected_and_preserved() -> None:
    raw = _make_pdf(
        [b"BT /F1 12 Tf 72 700 Td (Cover heading 2026) Tj ET q /Fm0 Do Q"],
        with_form=True,
        inherit_resources=True,
    )
    with pypdf_reader_context():
        reader = PdfReader(io.BytesIO(raw))
    # In the PDF page tree itself, /Resources sits on /Pages, not on the /Page object.
    page_ref = reader.root_object["/Pages"].get_object()["/Kids"][0]
    raw_page_obj = page_ref.get_object()
    assert "/Resources" not in raw_page_obj
    assert _has_form_xobject(raw_page_obj) is True

    page = reader.pages[0]
    assert _has_form_xobject(page) is True
    text, note = pdf_page_text(page)
    assert "Cover heading 2026" in text
    assert "Form revenue 4,275.5" in text
    assert note == APPENDED


def test_image_xobject_only_returns_false_and_skips_second_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream("Image caption 2026")], with_image_only=True)
    with pypdf_reader_context():
        page = PdfReader(io.BytesIO(raw)).pages[0]
    assert _has_form_xobject(page) is False

    calls: list[dict[str, Any]] = []
    real_extract = page.extract_text

    def spy_extract(*args: Any, **kwargs: Any) -> str:
        calls.append({"args": args, "kwargs": kwargs})
        return real_extract(*args, **kwargs)

    monkeypatch.setattr(page, "extract_text", spy_extract)
    text, note = pdf_page_text(page)
    assert "Image caption 2026" in text
    assert note is None
    assert len(calls) == 1


@pytest.mark.parametrize(
    "stub",
    [
        {"/Resources": "not-a-mapping"},
        {"/Resources": {"/XObject": "not-a-mapping"}},
        {"/Resources": {"/XObject": {"/X0": "not-a-mapping"}}},
    ],
)
def test_malformed_resources_or_xobject_fails_safe_true(stub: dict[str, Any]) -> None:
    assert _has_form_xobject(cast(PageObject, stub)) is True


def test_inspection_exception_fails_safe_true() -> None:
    class BrokenPage:
        def get_inherited(self, key: str) -> Any:
            raise PyPdfError("corrupt parent cycle")

    assert _has_form_xobject(cast(PageObject, BrokenPage())) is True


# --- 2. pdf_cover_pages -------------------------------------------------------------------------


def test_pdf_cover_pages_extracts_at_most_limit_and_does_not_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    streams = [_text_stream(f"Page {i} text") for i in range(1, 21)]
    raw = _make_pdf(streams)
    key = handoff._page_cache_key("", raw, handoff.configured_ocr_options().get("settings"))
    with handoff._PAGE_TEXT_LOCK:
        handoff._PAGE_TEXT.pop(key, None)

    extracted_count = 0
    real_pdf_page_text = handoff.pdf_page_text

    def counting_pdf_page_text(page: Any) -> tuple[str, str | None]:
        nonlocal extracted_count
        extracted_count += 1
        return real_pdf_page_text(page)

    monkeypatch.setattr(handoff, "pdf_page_text", counting_pdf_page_text)
    pages = handoff.pdf_cover_pages(raw, limit=3)
    assert len(pages) == 3
    assert extracted_count <= 3
    assert "Page 1 text" in pages[0]
    with handoff._PAGE_TEXT_LOCK:
        assert key not in handoff._PAGE_TEXT


def test_pdf_cover_pages_scans_past_blank_leading_pages_to_first_non_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    streams = [b"", b"", b"", b"", b""] + [_text_stream(f"Page {i} text") for i in range(6, 21)]
    raw = _make_pdf(streams)
    key = handoff._page_cache_key("", raw, handoff.configured_ocr_options().get("settings"))
    with handoff._PAGE_TEXT_LOCK:
        handoff._PAGE_TEXT.pop(key, None)

    extracted_count = 0
    real_pdf_page_text = handoff.pdf_page_text

    def counting_pdf_page_text(page: Any) -> tuple[str, str | None]:
        nonlocal extracted_count
        extracted_count += 1
        return real_pdf_page_text(page)

    monkeypatch.setattr(handoff, "pdf_page_text", counting_pdf_page_text)
    pages = handoff.pdf_cover_pages(raw, limit=3)
    assert len(pages) == 6
    assert extracted_count == 6
    assert "Page 6 text" in pages[5]
    assert not any(p.strip() for p in pages[:5])


def test_all_blank_scanned_pdf_refused_by_read_documents(tmp_path: Path) -> None:
    raw = _make_pdf([b"", b"", b"", b""])
    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "scan.pdf").write_bytes(raw)
    with pytest.raises(LaunchRefused, match="scanned image"):
        read_documents(folder)


def test_zero_page_pdf_returns_empty_list() -> None:
    writer = PdfWriter()
    out = io.BytesIO()
    writer.write(out)
    assert handoff.pdf_cover_pages(out.getvalue(), limit=3) == []


def test_invalid_limit_raises_value_error() -> None:
    with pytest.raises(ValueError, match="limit must be at least 1"):
        handoff.pdf_cover_pages(b"%PDF-1.4", limit=0)


def test_pdf_cover_pages_uses_existing_page_text_cache_without_reparsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _make_pdf([_text_stream(f"Page {i}") for i in range(1, 6)])
    key = handoff._page_cache_key("", raw, handoff.configured_ocr_options().get("settings"))
    cached_pages = ("", "", "", "", "Cached page 5")
    with handoff._PAGE_TEXT_LOCK:
        handoff._PAGE_TEXT[key] = cached_pages
    try:

        def refuse_reader(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("PdfReader must not run on cache hit")

        monkeypatch.setattr("pypdf.PdfReader", refuse_reader)
        assert handoff.pdf_cover_pages(raw, limit=3) == list(cached_pages)
        with handoff._PAGE_TEXT_LOCK:
            handoff._PAGE_TEXT[key] = ("Cover cached", "Page 2", "Page 3", "Page 4")
        assert handoff.pdf_cover_pages(raw, limit=3) == ["Cover cached", "Page 2", "Page 3"]
    finally:
        with handoff._PAGE_TEXT_LOCK:
            handoff._PAGE_TEXT.pop(key, None)


# --- 3. read_documents vs prepare ----------------------------------------------------------------


def test_read_documents_matches_prepare_without_full_pdf_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = _make_pdf(
        [_text_stream("FORM 10-K\nFor the fiscal year ended September 30, 2024")]
        + [_text_stream(f"Body page {i}") for i in range(2, 16)]
    )
    key = handoff._page_cache_key("", raw, handoff.configured_ocr_options().get("settings"))
    with handoff._PAGE_TEXT_LOCK:
        handoff._PAGE_TEXT.pop(key, None)

    folder = tmp_path / "issuer"
    folder.mkdir()
    (folder / "filing.pdf").write_bytes(raw)
    (folder / "ignored.ppt").write_bytes(b"OLE2")

    context_path = tmp_path / "context.json"
    sample_ctx = (
        Path(__file__).resolve().parents[1] / "cases/cpdr-context-cutoff/context.json"
    ).read_text()
    context_path.write_text(sample_ctx)

    real_pages = cpos_launch._pages

    def forbid_full_pdf_pages(name: str, data: bytes) -> list[str]:
        if data.startswith(b"%PDF"):
            raise AssertionError("read_documents must not call _pages on uncached PDFs")
        return real_pages(name, data)

    monkeypatch.setattr(cpos_launch, "_pages", forbid_full_pdf_pages)
    reading = read_documents(folder)

    monkeypatch.setattr(cpos_launch, "_pages", real_pages)
    prepared = prepare(context_path, folder, tmp_path / "out", config="sol-medium", cap="25")

    assert reading.documents == prepared.documents
    assert reading.ignored == prepared.ignored
    assert reading.documents[0]["kind"] == "financial_report"
    assert reading.documents[0]["period_end"] == "2024-09-30"


# --- 4. run_expectations.guess_kind Markdown cover tolerance ------------------------------------


@pytest.mark.parametrize(
    ("plain_page", "markdown_page"),
    [
        (
            "FORM 10-K\nFor the fiscal year ended September 30, 2024",
            "<!-- image -->\n# FORM 10-K\n**For the fiscal year ended** **September 30, 2024**",
        ),
        (
            "ANNUAL REPORT PURSUANT\nFor the fiscal year ended September 30, 2024",
            "| --- | --- |\n| **ANNUAL REPORT PURSUANT** |\n"
            + "**For the fiscal year ended** __September 30, 2024__",
        ),
        (
            "AMENDED AND RESTATED CREDIT AGREEMENT\nExecution Version",
            "<!-- image -->\n## AMENDED AND RESTATED CREDIT AGREEMENT\n**Execution Version**",
        ),
    ],
)
def test_markdown_cover_lines_classify_identically_to_plain_text(
    plain_page: str, markdown_page: str
) -> None:
    plain_guess = guess_kind("doc.pdf", [plain_page])
    md_guess = guess_kind("doc.pdf", [markdown_page])
    assert md_guess.kind == plain_guess.kind
    assert md_guess.executed == plain_guess.executed
    assert md_guess.period_end == plain_guess.period_end


def test_markdown_tolerance_preserves_xlsx_htm_and_txt_classification() -> None:
    xlsx_page = "Sheet Cover\nA1='FORM 10-K' | B1='For the fiscal year ended September 30, 2024'"
    xlsx_guess = guess_kind("report.xlsx", [xlsx_page])
    assert (xlsx_guess.kind, xlsx_guess.period_end) == ("financial_report", "2024-09-30")

    htm_page = (
        "Visible text of credit_agreement.htm, sha256 0000.\n"
        "AMENDED AND RESTATED CREDIT AGREEMENT\nExecution Version"
    )
    htm_guess = guess_kind("agreement.htm.jsonl", [htm_page])
    assert (htm_guess.kind, htm_guess.executed) == ("credit_agreement", True)

    txt_page = "L1: Exhibit 10.1\nCompliance Certificate"
    txt_guess = guess_kind("cert.txt", [txt_page])
    assert txt_guess.kind == "compliance_certificate"


def test_pdf_cover_pages_propagates_malformed_pdf_error() -> None:
    with pytest.raises(PyPdfError):
        handoff.pdf_cover_pages(b"%PDF-1.4\nnot-a-valid-pdf", limit=3)
