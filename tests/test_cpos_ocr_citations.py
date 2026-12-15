"""The CP-OS module checker flags a citation of a page read by OCR that does not say so."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from deploy_vii import preparation
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos_launch
from tests.test_pdf_text import FOOTER, _make_pdf, _mock_ocr, _text_stream

NAME = "Annual Report 2025.pdf"
ISSUE = (
    f"`{NAME}` page 2 was read by OCR, so its figures may be misread: check each figure taken "
    "from it against the original's arithmetic or another page, and add `read by OCR` to the "
    "Basis line or Source cell that cites it."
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
        f"Basis: {NAME}, page 3.",  # a page with a text layer
        f"Basis: {NAME}, page 12.",  # not page 2
        "Basis: Other.pdf, page 2.",  # another file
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
