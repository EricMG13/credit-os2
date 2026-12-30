"""The CP-OS module checker flags a citation of a page read by OCR that does not say so."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from types import SimpleNamespace

import pytest

from deploy_vii import preparation
from deploy_workflow.credit_os_chips import Resolved, key_index, scan
from deploy_workflow.model import handoff
from deploy_workflow.owners import cpos, cpos_launch
from tests.test_cpos_launch import answer, good_task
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
    return SimpleNamespace(prior_issues=None, sources={NAME: raw, "notes.txt": b"Background"})


@pytest.mark.parametrize(
    ("line", "expected_site"),
    [
        (f"Net debt was 4,003.0.\nBasis: {NAME}, page 2.", f"line 2 ({NAME}, page 2)"),
        (f"| Net debt | 4,003.0 | {NAME}, page 2 |", f"line 1 ({NAME}, page 2)"),
        (f"Basis: {NAME}, pages 1-3.", f"line 1 ({NAME}, pages 1-3)"),
        (f"Basis: {NAME}, pages 1–2, 3.", f"line 1 ({NAME}, pages 1–2, 3)"),
        (
            f"| Net debt | 4,003.0 | {NAME}, page 2, 2025 accounts |",
            f"line 1 ({NAME}, page 2)",
        ),  # a number after the page
        (f"| Net debt | 4,003.0 | {NAME} p. 2 |", f"line 1 ({NAME} p. 2)"),  # other page markers
        (f"| Net debt | 4,003.0 | {NAME}, pp. 1–3 |", f"line 1 ({NAME}, pp. 1–3)"),
        (f"| Net debt | 4,003.0 | {NAME}, page: 2 |", f"line 1 ({NAME}, page: 2)"),
        # The marker counts only as its own item: these forms are no Basis item the library reads.
        (f"Basis: {NAME}, page 2 (read by OCR).", f"line 1 ({NAME}, page 2)"),
        (f"Basis: {NAME}, page 2, read by OCR.", f"line 1 ({NAME}, page 2)"),
        (f"Basis: {NAME}, page 2; Read by OCR.", f"line 1 ({NAME}, page 2)"),
        (f"Basis: {NAME}, page 2 (not read by OCR).", f"line 1 ({NAME}, page 2)"),
        (
            f"Basis: {NAME}, page 2 | read by OCR.",
            f"line 1 ({NAME}, page 2)",
        ),  # the library reads Basis items at `; ` only
        (f"Basis: {NAME}, page 2; read by OCR..", f"line 1 ({NAME}, page 2)"),
        # The library joins a file name's words by any whitespace.
        ("Basis: Annual  Report 2025.pdf, page 2.", f"line 1 ({NAME}, page 2)"),
        ("Basis: Annual\u00a0Report 2025.pdf, page 2.", f"line 1 ({NAME}, page 2)"),
        (
            f"| Net debt | 4,003.0 | {NAME} , page 2 |",
            f"line 1 ({NAME} , page 2)",
        ),  # `key_index` reads a space before the comma
    ],
)
def test_a_citation_of_an_ocr_page_without_the_marker_is_flagged(
    task: SimpleNamespace, line: str, expected_site: str
) -> None:
    assert cpos_launch._ocr_citation_issues(task, line) == (
        f"{ISSUE} Unmarked citations: {expected_site}.",
    )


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
    assert cpos_launch._ocr_citation_issues(task, text) == (
        f"{ISSUE} Unmarked citations: line 1 ({NAME}, page 2), line 3 ({NAME}, page 2).",
    )


def test_without_ocr_nothing_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_pdf([_text_stream(FOOTER), b""])
    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)
    task = SimpleNamespace(prior_issues=None, sources={NAME: raw})
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 2.") == ()


def test_a_page_ocr_added_text_to_is_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mostly-image page keeps its own text and gains OCR text after it: its figures may be
    OCR's, so a citation of it must say so."""
    _mock_ocr(monkeypatch, CHART_OCR)
    task = SimpleNamespace(prior_issues=None, sources={NAME: _blank_image_pdf(1000, 700)})
    issue = ISSUE.replace("page 2", "page 1")
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.") == (
        f"{issue} Unmarked citations: line 1 ({NAME}, page 1).",
    )


def test_an_image_page_ocr_added_nothing_to_is_not_flagged(monkeypatch: pytest.MonkeyPatch) -> None:
    """When OCR finds nothing on a mostly-image page, its text is the page's own: no OCR figures."""
    _mock_ocr(monkeypatch, "")
    task = SimpleNamespace(prior_issues=None, sources={NAME: _blank_image_pdf(1000, 700)})
    page = handoff._pages(NAME, task.sources[NAME])[0]
    assert preparation.IMAGE_PAGE in page  # the page was judged mostly an image
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.") == ()


def test_issues_are_ordered_by_file_then_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    blank = _make_pdf([b"", _text_stream(FOOTER), b""])
    task = SimpleNamespace(prior_issues=None, sources={"b.pdf": blank, "a.pdf": blank})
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


@pytest.mark.parametrize(
    ("prior", "flagged"),
    [
        (None, True),  # judged for the first time
        ((ISSUE,), True),  # sent back for it before: still owed
        ((), False),  # accepted before: a recheck does not add the rule
        (("Another issue.",), False),
    ],
)
def test_a_recheck_repeats_the_rule_only_where_it_was_given(
    task: SimpleNamespace, prior: tuple[str, ...] | None, flagged: bool
) -> None:
    """An answer judged before OCR could reach its page (a run started without the tools, or an
    OCR timeout) never read OCR text: its recheck on Resume, directory reuse or a host relaunch
    gives this rule only if the first judgement did (as `_unstated_scale`)."""
    task.prior_issues = prior
    got = cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 2.")
    expected = f"{ISSUE} Unmarked citations: line 1 ({NAME}, page 2)."
    assert got == ((expected,) if flagged else ())


def test_an_answer_accepted_without_ocr_is_not_sent_back_on_resume(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Accepted where OCR did not run; rechecked from its retained review in a new process where
    OCR now reads the page: the accepted answer stays accepted."""
    prepared, task, context = good_task(tmp_path, "CP-2")
    pdf = _blank_image_pdf(1000, 700)  # a chart image over a footer of real text
    task = dataclasses.replace(task, sources={**task.sources, "annual.pdf": pdf})
    text = answer(context, list(prepared.plan.layout.routes))
    sha = hashlib.sha256(pdf).hexdigest()
    text = text.replace("## Sources\n\n", f"## Sources\n\n- annual.pdf {sha}\n", 1)
    assert "Basis: annual.txt, page 2" in text
    raw = text.replace("Basis: annual.txt, page 2", "Basis: annual.pdf, page 1").encode()
    check = cpos_launch.checker(prepared.layout)

    monkeypatch.setattr(preparation.shutil, "which", lambda _cmd: None)  # no OCR at first
    assert preparation.OCR_ADDED_MARK not in handoff._pages("annual.pdf", pdf)[0]
    assert cpos._checked_handoff(task, raw, check) == ()
    review = tmp_path / "1.review.json"
    review.write_text(
        json.dumps({"response_sha256": hashlib.sha256(raw).hexdigest(), "issues": []})
    )

    handoff._PAGE_TEXT.clear()  # a new process: the resume, now with OCR
    _mock_ocr(monkeypatch, CHART_OCR)
    assert preparation.OCR_ADDED_MARK in handoff._pages("annual.pdf", pdf)[0]
    assert cpos._judge(task, raw, check, review) == ()
    # Judged afresh, the same answer is sent back for the OCR page.
    assert any("read by OCR" in issue for issue in cpos._checked_handoff(task, raw, check))


def test_an_answer_sent_back_before_and_clean_now_is_judged_afresh_for_ocr(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sent back before for another issue that it no longer has, the answer would be newly
    accepted: `cpos._judge` checks it as never judged, so an OCR page it cites is flagged."""
    prepared, task, context = good_task(tmp_path, "CP-2")
    pdf = _blank_image_pdf(1000, 700)
    task = dataclasses.replace(task, sources={**task.sources, "annual.pdf": pdf})
    text = answer(context, list(prepared.plan.layout.routes))
    sha = hashlib.sha256(pdf).hexdigest()
    text = text.replace("## Sources\n\n", f"## Sources\n\n- annual.pdf {sha}\n", 1)
    raw = text.replace("Basis: annual.txt, page 2", "Basis: annual.pdf, page 1").encode()
    check = cpos_launch.checker(prepared.layout)
    _mock_ocr(monkeypatch, CHART_OCR)
    review = tmp_path / "1.review.json"
    earlier = {"response_sha256": hashlib.sha256(raw).hexdigest(), "issues": ["Another issue."]}
    review.write_text(json.dumps(earlier))
    issues = cpos._judge(task, raw, check, review)
    assert "Another issue." not in issues
    assert any("`annual.pdf` page 1 was read by OCR" in issue for issue in issues)


def test_a_citation_of_a_page_past_the_ocr_cap_is_not_flagged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The page was not read, so no figure on it came from OCR."""
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    task = SimpleNamespace(prior_issues=None, sources={NAME: _make_pdf([b""] * 25)})
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 21.") == ()
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 20.") != ()


def test_marked_ocr_is_checked_per_table_cell(task: SimpleNamespace) -> None:
    """`read by OCR` in another cell on the same row must not excuse an unmarked citation cell."""
    expected = (f"{ISSUE} Unmarked citations: line 1 ({NAME}, page 2).",)
    assert (
        cpos_launch._ocr_citation_issues(
            task, f"| read by OCR | Net debt | 4,003.0 | {NAME}, page 2 |"
        )
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(
            task, f"| Net debt | 4,003.0 | {NAME}, page 2 | Other.pdf, page 1; read by OCR |"
        )
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(
            task, f"| Net debt | 4,003.0 | {NAME}, page 2; read by OCR |"
        )
        == ()
    )


def test_table_row_source_citations_of_ocr_pages_are_flagged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Table rows naming a PDF in col 0 or `source_id` resolve bare `page N` citations."""
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    ocr_pdf = _make_pdf([b""])
    text_pdf = _make_pdf([_text_stream(FOOTER)])
    task = SimpleNamespace(prior_issues=None, sources={"a.pdf": ocr_pdf, "b.pdf": text_pdf})
    base = (
        "`a.pdf` page 1 was read by OCR, so its figures may be misread: check each figure taken "
        "from it against the original's arithmetic or another page, then add `; read by OCR` as "
        "its own item after the citation in the Basis line or Source cell, as in "
        "`a.pdf, page 1; read by OCR`."
    )
    expected = (f"{base} Unmarked citations: line 1 (page 1).",)
    assert (
        cpos_launch._ocr_citation_issues(task, "| a.pdf | Net debt | 4,003.0 | page 1 |")
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(task, "| `a.pdf` | Net debt | 4,003.0 | page 1 |")
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(
            task, "| a.pdf | Net debt | 4,003.0 | page 1; read by OCR |"
        )
        == ()
    )
    assert (
        cpos_launch._ocr_citation_issues(task, "| a.pdf | Net debt | 4,003.0 | b.pdf, page 1 |")
        == ()
    )
    assert (
        cpos_launch._ocr_citation_issues(task, "| a.pdf | Net debt | 4,003.0 | Other.pdf, page 1 |")
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(
            task, "| a.pdf | Net debt | 4,003.0 | Other.pdf, page 1, page 2 |"
        )
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(task, "| a.pdf | Net debt | 4,003.0 | Other.pdf: page 1 |")
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(task, "| a.pdf | Net debt | 4,003.0 | b.pdf (page 1) |")
        == expected
    )
    assert (
        cpos_launch._ocr_citation_issues(task, "| a.pdf | Net debt | 4,003.0 | Note 1.a page 1 |")
        == expected
    )
    table = (
        "| Metric | Value | source_id | Page |\n"
        "| --- | --- | --- | --- |\n"
        "| Net debt | 4,003.0 | a.pdf | page 1 |"
    )
    assert cpos_launch._ocr_citation_issues(task, table) == (
        f"{base} Unmarked citations: line 3 (page 1).",
    )
    backtick_table = (
        "| Metric | Value | source_id | Page |\n"
        "| --- | --- | --- | --- |\n"
        "| Net debt | 4,003.0 | `a.pdf` | page 1 |"
    )
    assert cpos_launch._ocr_citation_issues(task, backtick_table) == (
        f"{base} Unmarked citations: line 3 (page 1).",
    )


def test_ocr_citation_matches_credit_os_chips_scan_on_mixed_and_stray_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every OCR page chip `credit_os_chips.scan` draws must be flagged by
    `_ocr_citation_issues`."""
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    ocr_pdf = _make_pdf([b"", b"", b""])
    text_pdf = _make_pdf([_text_stream(FOOTER)])
    task = SimpleNamespace(prior_issues=None, sources={"a.pdf": ocr_pdf, "b.pdf": text_pdf})
    idx = key_index(("a.pdf", "b.pdf"))
    row_a = Resolved("a.pdf", None, "a.pdf")

    cases = [
        ("a.pdf: page 1", {1}),
        ("a.pdf (page 1)", {1}),
        ("b.pdf (page 1)", {1}),
        ("Revenue, page 3, page 1", {1}),
        ("Other.pdf, page 1, page 2", {1, 2}),
        ("Revenue, page 1", set()),
        ("web-abcdef, page 1, page 2", set()),
        ("b.pdf, page 1", set()),
    ]
    for cell, expected_pages in cases:
        drawn = {
            loc["page"]
            for _, loc in scan(cell, idx, row_key=row_a)
            if loc["kind"] == "issuer_page" and loc["source"] == "a.pdf"
        }
        assert drawn == expected_pages
        issues = cpos_launch._ocr_citation_issues(task, f"| a.pdf | Net debt | 4,003.0 | {cell} |")
        assert len(issues) == len(drawn)
        for issue, n in zip(issues, sorted(drawn), strict=True):
            base = (
                f"`a.pdf` page {n} was read by OCR, so its figures may be misread: check each "
                "figure taken from it against the original's arithmetic or another page, then add "
                "`; read by OCR` as its own item after the citation in the Basis line or Source "
                f"cell, as in `a.pdf, page {n}; read by OCR`."
            )
            assert issue.startswith(f"{base} Unmarked citations: line 1 (")


@pytest.mark.parametrize(
    "ocr_text",
    [
        "Air Canada Corporate Presentation",
        "Cover 4 Divider 8 Section 2",
        "HQ Mühlenplatz9 Lucerne 2",
        "Annual Report 2025",
    ],
)
def test_decorative_ocr_added_pages_with_no_new_figures_are_not_flagged(
    monkeypatch: pytest.MonkeyPatch, ocr_text: str
) -> None:
    _mock_ocr(monkeypatch, ocr_text)
    pdf = _blank_image_pdf(1000, 700, text="Annual Report 2025")
    task = SimpleNamespace(prior_issues=None, sources={NAME: pdf})
    assert cpos_launch._ocr_pages(task) == {}
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.") == ()


@pytest.mark.parametrize(
    "ocr_text",
    [
        CHART_OCR,
        "Revenue 20",
        "Debt USD 8 million",
        "Margin 5%",
        "Leverage 3x",
        "Ratio 1.2",
        "Spread 4 bp",
        "Capex 5M",
    ],
)
def test_ocr_added_pages_with_new_quantitative_figures_are_flagged(
    monkeypatch: pytest.MonkeyPatch, ocr_text: str
) -> None:
    _mock_ocr(monkeypatch, ocr_text)
    pdf = _blank_image_pdf(1000, 700, text="Annual Report 2025")
    task = SimpleNamespace(prior_issues=None, sources={NAME: pdf})
    assert cpos_launch._ocr_pages(task) == {NAME: frozenset({1})}
    (issue,) = cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.")
    assert issue.startswith(f"`{NAME}` page 1 was read by OCR")
    assert f"Unmarked citations: line 1 ({NAME}, page 1)." in issue


def test_malformed_ocr_added_marker_without_closing_bracket_fails_closed() -> None:
    page = f"Annual Report 2025\n\n[{preparation.OCR_ADDED_MARK}: unclosed marker\nCover only"
    assert cpos_launch._ocr_added_has_new_figure(page) is True


def test_wide_range_citation_reports_exact_physical_line_and_bounded_snippet(
    task: SimpleNamespace,
) -> None:
    text = (
        "## Findings\n\n"
        "### Key findings\n"
        f"Basis: {NAME}, pages 1-3.\n"
    )
    (issue,) = cpos_launch._ocr_citation_issues(task, text)
    assert f"Unmarked citations: line 4 ({NAME}, pages 1-3)." in issue
    assert "`Annual Report" not in issue.split("Unmarked citations:")[1]


def test_whole_document_inventory_sweep_exempt_only_in_search_corpus_tables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    footer_page = _text_stream(FOOTER)
    five_page_pdf = _make_pdf([footer_page, footer_page, b"", footer_page, footer_page])
    task = SimpleNamespace(prior_issues=None, sources={"a.pdf": five_page_pdf})

    exempt_s00 = (
        "## Findings\n\n### Search log\n\n"
        "| ID | Scope | Coverage |\n"
        "| --- | --- | --- |\n"
        "| S00 | Search corpus | a.pdf, pages 1–5 |\n"
    )
    assert cpos_launch._ocr_citation_issues(task, exempt_s00) == ()

    exempt_supplied = (
        "## Findings\n\n### Search coverage\n\n"
        "| Scope | Documents |\n"
        "| --- | --- |\n"
        "| Supplied issuer documents | a.pdf, pages 1–5 |\n"
    )
    assert cpos_launch._ocr_citation_issues(task, exempt_supplied) == ()

    # Partial range, Sources, Source coverage and period fit, Key findings, and Basis stay flagged.
    partial = exempt_s00.replace("pages 1–5", "pages 1–3")
    assert len(cpos_launch._ocr_citation_issues(task, partial)) == 1

    in_sources = (
        "## Sources\n\n"
        "| ID | Scope | Coverage |\n"
        "| --- | --- | --- |\n"
        "| S00 | Search corpus | a.pdf, pages 1–5 |\n"
    )
    assert len(cpos_launch._ocr_citation_issues(task, in_sources)) == 1

    in_period_fit = (
        "## Findings\n\n### Source coverage and period fit\n\n"
        "| ID | Scope | Coverage |\n"
        "| --- | --- | --- |\n"
        "| S00 | Search corpus | a.pdf, pages 1–5 |\n"
    )
    assert len(cpos_launch._ocr_citation_issues(task, in_period_fit)) == 1

    in_reader = (
        "## Findings\n\n### Key findings\n\n"
        "| ID | Scope | Coverage |\n"
        "| --- | --- | --- |\n"
        "| S00 | Search corpus | a.pdf, pages 1–5 |\n"
    )
    assert len(cpos_launch._ocr_citation_issues(task, in_reader)) == 1

    in_basis = "## Findings\n\n### Search coverage\n\nBasis: a.pdf, pages 1–5.\n"
    assert len(cpos_launch._ocr_citation_issues(task, in_basis)) == 1


def test_legacy_prior_issue_without_line_suffix_still_matches_on_recheck(
    task: SimpleNamespace,
) -> None:
    legacy_prior = (
        f"`{NAME}` page 2 was read by OCR, so its figures may be misread: check each figure "
        "taken from it against the original's arithmetic or another page, then add "
        "`; read by OCR` as its own item after the citation in the Basis line or Source cell, "
        f"as in `{NAME}, page 2; read by OCR`."
    )
    task.prior_issues = (legacy_prior,)
    text = f"Net debt was 4,003.0.\nBasis: {NAME}, page 2."
    (issue,) = cpos_launch._ocr_citation_issues(task, text)
    assert issue == f"{ISSUE} Unmarked citations: line 2 ({NAME}, page 2)."
