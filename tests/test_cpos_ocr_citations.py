"""The CP-OS module checker flags a citation of a page read by OCR that does not say so."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from deploy_vii import preparation
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_cpos_launch import good_task
from tests.test_pdf_text import (
    CHART_OCR,
    FOOTER,
    _blank_image_pdf,
    _make_pdf,
    _mock_ocr,
    _text_stream,
)

NAME = "Annual Report 2025.pdf"
ISSUE = (
    f"`{NAME}` page 2 was read by OCR, so its figures may be misread: check each figure taken "
    "from it against the original's arithmetic or another page, then add `; read by OCR` as its "
    "own item after the citation in the Basis line or Source cell, as in "
    f"`{NAME}, page 2; read by OCR`."
)


@pytest.fixture(autouse=True)
def fresh_pages() -> None:
    """The checker reads pages through the handoff cache: each test reads them afresh."""
    handoff._PAGE_TEXT.clear()


@pytest.fixture
def task(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A PDF whose page 2 has no text layer, read by (mocked) OCR; page 1 and 3 have text."""
    raw = _make_pdf([_text_stream(FOOTER), b"", _text_stream("Revenue 1,003.0 in 2025")])
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    return SimpleNamespace(sources={NAME: raw, "notes.txt": b"Background"})


@pytest.mark.parametrize(
    "line",
    [
        f"Net debt was 4,003.0.\nBasis: {NAME}, page 2.",
        f"| Net debt | 4,003.0 | {NAME}, page 2 |",
        f"Basis: {NAME}, pages 1-3.",
        f"Basis: {NAME}, pages 1–2, 3.",
        f"| Net debt | 4,003.0 | {NAME}, page 2, 2025 accounts |",  # a number after the page
        f"| Net debt | 4,003.0 | {NAME} p. 2 |",  # the library's other page markers
        f"| Net debt | 4,003.0 | {NAME}, pp. 1–3 |",
        f"| Net debt | 4,003.0 | {NAME}, page: 2 |",
        # The marker counts only as its own item: these forms are no Basis item the library reads.
        f"Basis: {NAME}, page 2 (read by OCR).",
        f"Basis: {NAME}, page 2, read by OCR.",
        f"Basis: {NAME}, page 2; Read by OCR.",
        f"Basis: {NAME}, page 2 (not read by OCR).",
        f"Basis: {NAME}, page 2 | read by OCR.",  # the library reads Basis items at `; ` only
        f"Basis: {NAME}, page 2; read by OCR..",
        # The library joins a file name's words by any whitespace.
        "Basis: Annual  Report 2025.pdf, page 2.",
        "Basis: Annual\u00a0Report 2025.pdf, page 2.",
        f"| Net debt | 4,003.0 | {NAME} , page 2 |",  # `key_index` reads a space before the comma
    ],
)
def test_a_citation_of_an_ocr_page_without_the_marker_is_flagged(
    task: SimpleNamespace, line: str
) -> None:
    assert cpos_launch._ocr_citation_issues(task, line) == (ISSUE,)


@pytest.mark.parametrize(
    "line",
    [
        f"Net debt was 4,003.0.\nBasis: {NAME}, page 2; read by OCR.",
        f"| Net debt | 4,003.0 | {NAME}, page 2; read by OCR |",
        f"Net debt was 4,003.0.\nBasis: read by OCR; {NAME}, page 2.",  # the marker first
        f"| Net debt | 4,003.0 | {NAME}, page 2; read by OCR. |",  # a cell's closing full stop
        f"- Basis: {NAME}, page 2; read by OCR.",
        f"Basis: {NAME}, page 3.",  # a page with a text layer
        f"Basis: {NAME}, page 12.",  # not page 2
        "Basis: Other.pdf, page 2.",  # another file
        f"Basis: Draft {NAME}, page 2.",  # a longer file name ending in this one
        f"Basis: Old{NAME}, page 2.",
        f"Basis: {NAME}, page 20.",
        "Net debt was 4,003.0 on page 2.",  # no file named
    ],
)
def test_a_marked_citation_or_another_page_is_not_flagged(task: SimpleNamespace, line: str) -> None:
    assert cpos_launch._ocr_citation_issues(task, line) == ()


def test_one_issue_per_page_however_often_it_is_cited(task: SimpleNamespace) -> None:
    text = f"Basis: {NAME}, page 2.\n\nBasis: {NAME}, page 2.\n"
    assert cpos_launch._ocr_citation_issues(task, text) == (ISSUE,)


def test_without_ocr_nothing_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_pdf([_text_stream(FOOTER), b""])
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    task = SimpleNamespace(sources={NAME: raw})
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 2.") == ()


def test_a_page_ocr_added_text_to_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mostly-image page keeps its own text and gains OCR text after it: its figures may be
    OCR's, so a citation of it must say so."""
    _mock_ocr(monkeypatch, CHART_OCR)
    task = SimpleNamespace(sources={NAME: _blank_image_pdf(1000, 700)})
    issue = ISSUE.replace("page 2", "page 1")
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.") == (issue,)


def test_an_image_page_ocr_added_nothing_to_is_not_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    """When OCR finds nothing on a mostly-image page, its text is the page's own: no OCR figures."""
    _mock_ocr(monkeypatch, "")
    task = SimpleNamespace(sources={NAME: _blank_image_pdf(1000, 700)})
    page = handoff._pages(NAME, task.sources[NAME])[0]
    assert preparation.IMAGE_PAGE in page  # the page was judged mostly an image
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.") == ()


def test_issues_are_ordered_by_file_then_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    blank = _make_pdf([b"", _text_stream(FOOTER), b""])
    task = SimpleNamespace(sources={"b.pdf": blank, "a.pdf": blank})
    text = "Basis: b.pdf, pages 1, 3; a.pdf, page 3; a.pdf, page 1."
    issues = cpos_launch._ocr_citation_issues(task, text)
    assert [issue.split(" was")[0] for issue in issues] == [
        "`a.pdf` page 1",
        "`a.pdf` page 3",
        "`b.pdf` page 1",
        "`b.pdf` page 3",
    ]


def test_a_file_name_with_pattern_characters_is_read_literally(task: SimpleNamespace) -> None:
    name = "AR (2025) [final]+.pdf"
    task.sources = {name: task.sources[NAME]}
    (issue,) = cpos_launch._ocr_citation_issues(task, f"Basis: {name}, page 2.")
    assert issue.startswith(f"`{name}` page 2 was read by OCR")
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {name}, page 2; read by OCR.") == ()


def test_the_module_checker_returns_the_ocr_issues(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checker a module's loop runs carries the OCR citation issues for its answer."""
    from tests.test_cpos_launch import answer

    prepared, task, context = good_task(tmp_path, "CP-1")
    raw = answer(context, list(prepared.plan.layout.routes)).encode()
    seen: list[str] = []

    def issues(got, text: str) -> tuple[str, ...]:
        seen.append(text)
        return ("OCR issue",) if got is task else ()

    monkeypatch.setattr(cpos_launch, "_ocr_citation_issues", issues)
    check = cpos_launch.checker(prepared.layout)
    assert "OCR issue" in check(task, raw)
    assert seen == [raw.decode()]


def test_a_citation_of_a_page_past_the_ocr_cap_is_not_flagged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The page was not read, so no figure on it came from OCR."""
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    task = SimpleNamespace(sources={NAME: _make_pdf([b""] * 25)})
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 21.") == ()
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 20.") != ()
