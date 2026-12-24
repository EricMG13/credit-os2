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


def unmarked(*excerpts: str) -> str:
    """The extended form's tail, written from the excerpts the answer key names."""
    return " Unmarked here: " + "; ".join(f'"{excerpt}"' for excerpt in excerpts) + "."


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
    ("line", "excerpt"),
    [
        (f"Net debt was 4,003.0.\nBasis: {NAME}, page 2.", f"Basis: {NAME}, page 2"),
        (f"| Net debt | 4,003.0 | {NAME}, page 2 |", f"{NAME}, page 2"),
        (f"Basis: {NAME}, pages 1-3.", f"Basis: {NAME}, pages 1-3"),
        (f"Basis: {NAME}, pages 1–2, 3.", f"Basis: {NAME}, pages 1–2, 3"),
        # a number after the page
        (f"| Net debt | 4,003.0 | {NAME}, page 2, 2025 accounts |", f"{NAME}, page 2, 2025"),
        # the library's other page markers
        (f"| Net debt | 4,003.0 | {NAME} p. 2 |", f"{NAME} p. 2"),
        (f"| Net debt | 4,003.0 | {NAME}, pp. 1–3 |", f"{NAME}, pp. 1–3"),
        (f"| Net debt | 4,003.0 | {NAME}, page: 2 |", f"{NAME}, page: 2"),
        # The marker counts only as its own item: these forms are no Basis item the library reads.
        (f"Basis: {NAME}, page 2 (read by OCR).", f"Basis: {NAME}, page 2"),
        (f"Basis: {NAME}, page 2, read by OCR.", f"Basis: {NAME}, page 2"),
        (f"Basis: {NAME}, page 2; Read by OCR.", f"Basis: {NAME}, page 2"),
        (f"Basis: {NAME}, page 2 (not read by OCR).", f"Basis: {NAME}, page 2"),
        # the library reads Basis items at `; ` only
        (f"Basis: {NAME}, page 2 | read by OCR.", f"Basis: {NAME}, page 2"),
        (f"Basis: {NAME}, page 2; read by OCR..", f"Basis: {NAME}, page 2"),
        # The library joins a file name's words by any whitespace.
        ("Basis: Annual  Report 2025.pdf, page 2.", f"Basis: {NAME}, page 2"),
        ("Basis: Annual\u00a0Report 2025.pdf, page 2.", f"Basis: {NAME}, page 2"),
        # `key_index` reads a space before the comma
        (f"| Net debt | 4,003.0 | {NAME} , page 2 |", f"{NAME} , page 2"),
    ],
)
def test_a_citation_of_an_ocr_page_without_the_marker_is_flagged(
    task: SimpleNamespace, line: str, excerpt: str
) -> None:
    assert cpos_launch._ocr_citation_issues(task, line) == (ISSUE + unmarked(excerpt),)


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
        ISSUE + unmarked(f"Basis: {NAME}, page 2"),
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
    issue = ISSUE.replace("page 2", "page 1") + unmarked(f"Basis: {NAME}, page 1")
    assert cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 1.") == (issue,)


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


EXTENDED = ISSUE + unmarked(f"Basis: {NAME}, page 2")


@pytest.mark.parametrize(
    ("prior", "expected"),
    [
        (None, (EXTENDED,)),  # judged for the first time
        ((ISSUE,), (ISSUE,)),  # sent back for it before in the short form: still owed, as saved
        ((EXTENDED,), (EXTENDED,)),  # sent back in the extended form
        ((), ()),  # accepted before: a recheck does not add the rule
        (("Another issue.",), ()),
        ((ISSUE + unmarked("Basis: Other.pdf, page 2"),), ()),  # other excerpts: not repeated
    ],
)
def test_a_recheck_repeats_the_rule_only_where_it_was_given(
    task: SimpleNamespace, prior: tuple[str, ...] | None, expected: tuple[str, ...]
) -> None:
    """An answer judged before OCR could reach its page (a run started without the tools, or an
    OCR timeout) never read OCR text: its recheck on Resume, directory reuse or a host relaunch
    gives this rule only if the first judgement did (as `_unstated_scale`), in the form saved."""
    task.prior_issues = prior
    got = cpos_launch._ocr_citation_issues(task, f"Basis: {NAME}, page 2.")
    assert got == expected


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
    extended = ISSUE + unmarked(f"{NAME}, page 2")
    assert cpos_launch._ocr_citation_issues(
        task, f"| read by OCR | Net debt | 4,003.0 | {NAME}, page 2 |"
    ) == (extended,)
    assert cpos_launch._ocr_citation_issues(
        task, f"| Net debt | 4,003.0 | {NAME}, page 2 | Other.pdf, page 1; read by OCR |"
    ) == (extended,)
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
    short = (
        "`a.pdf` page 1 was read by OCR, so its figures may be misread: check each figure taken "
        "from it against the original's arithmetic or another page, then add `; read by OCR` as "
        "its own item after the citation in the Basis line or Source cell, as in "
        "`a.pdf, page 1; read by OCR`."
    )

    def flagged(text: str, excerpt: str) -> None:
        assert cpos_launch._ocr_citation_issues(task, text) == (short + unmarked(excerpt),)

    def clear(text: str) -> None:
        assert cpos_launch._ocr_citation_issues(task, text) == ()

    flagged("| a.pdf | Net debt | 4,003.0 | page 1 |", "page 1")
    flagged("| `a.pdf` | Net debt | 4,003.0 | page 1 |", "page 1")
    clear("| a.pdf | Net debt | 4,003.0 | page 1; read by OCR |")
    clear("| a.pdf | Net debt | 4,003.0 | b.pdf, page 1 |")
    flagged("| a.pdf | Net debt | 4,003.0 | Other.pdf, page 1 |", "Other.pdf, page 1")
    flagged("| a.pdf | Net debt | 4,003.0 | Other.pdf, page 1, page 2 |", "Other.pdf, page 1")
    flagged("| a.pdf | Net debt | 4,003.0 | Other.pdf: page 1 |", "Other.pdf: page 1")
    flagged("| a.pdf | Net debt | 4,003.0 | b.pdf (page 1) |", "b.pdf (page 1")
    flagged("| a.pdf | Net debt | 4,003.0 | Note 1.a page 1 |", "Note 1.a page 1")
    table = (
        "| Metric | Value | source_id | Page |\n"
        "| --- | --- | --- | --- |\n"
        "| Net debt | 4,003.0 | a.pdf | page 1 |"
    )
    flagged(table, "page 1")
    flagged(table.replace("| a.pdf |", "| `a.pdf` |"), "page 1")


def test_a_prose_cell_of_a_pdf_row_is_named_while_another_row_is_marked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cell is judged alone, so its excerpt tells the writer which cell lacks the marker."""
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    task = SimpleNamespace(prior_issues=None, sources={"a.pdf": _make_pdf([b""])})
    table = (
        "| Metric | Note | Basis |\n"
        "| --- | --- | --- |\n"
        "| a.pdf | Net debt fell to 4,003.0 on page 1 | |\n"
        "| a.pdf | Revenue 1,003.0 | a.pdf, page 1; read by OCR |"
    )
    (issue,) = cpos_launch._ocr_citation_issues(task, table)
    assert issue.endswith(unmarked("Net debt fell to 4,003.0 on page 1"))


def test_each_unmarked_citation_on_a_long_file_name_shows_its_own_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The last 80 characters end at the citation, so a long name does not hide its pages."""
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    name = "Long-" + "n" * 85 + ".pdf"
    task = SimpleNamespace(prior_issues=None, sources={name: _make_pdf([b"", b""])})
    text = f"Basis: {name}, page 1; {name}, page 2."
    tail = "n" * 68 + ".pdf, page "
    first, second = cpos_launch._ocr_citation_issues(task, text)
    assert first.endswith(unmarked(tail + "1"))
    assert second.endswith(unmarked(tail + "2"))
    assert first.startswith(f"`{name}` page 1 was read by OCR")
    assert second.startswith(f"`{name}` page 2 was read by OCR")


def test_two_segments_on_one_page_give_both_excerpts(task: SimpleNamespace) -> None:
    text = f"Basis: {NAME}, page 2.\n\n| Net debt | 4,003.0 | {NAME}, page 2 |\n"
    assert cpos_launch._ocr_citation_issues(task, text) == (
        ISSUE + unmarked(f"Basis: {NAME}, page 2", f"{NAME}, page 2"),
    )


def test_more_than_ten_excerpts_give_ten_and_the_count(task: SimpleNamespace) -> None:
    text = "\n".join(f"Line {number}: Basis: {NAME}, page 2." for number in range(1, 13))
    ten = "; ".join(f'"Line {number}: Basis: {NAME}, page 2"' for number in range(1, 11))
    assert cpos_launch._ocr_citation_issues(task, text) == (
        ISSUE + f" Unmarked here: {ten}; and 2 more.",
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
        ("a.pdf: page 1", {1: "a.pdf: page 1"}),
        ("a.pdf (page 1)", {1: "a.pdf (page 1"}),
        ("b.pdf (page 1)", {1: "b.pdf (page 1"}),
        ("Revenue, page 3, page 1", {1: "Revenue, page 3, page 1"}),
        ("Other.pdf, page 1, page 2", {1: "Other.pdf, page 1", 2: "Other.pdf, page 1, page 2"}),
        ("Revenue, page 1", {}),
        ("web-abcdef, page 1, page 2", {}),
        ("b.pdf, page 1", {}),
    ]
    for cell, excerpts in cases:
        drawn = {
            loc["page"]
            for _, loc in scan(cell, idx, row_key=row_a)
            if loc["kind"] == "issuer_page" and loc["source"] == "a.pdf"
        }
        assert drawn == set(excerpts)
        issues = cpos_launch._ocr_citation_issues(task, f"| a.pdf | Net debt | 4,003.0 | {cell} |")
        expected_issues = tuple(
            f"`a.pdf` page {n} was read by OCR, so its figures may be misread: check each "
            "figure taken from it against the original's arithmetic or another page, then add "
            "`; read by OCR` as its own item after the citation in the Basis line or Source cell, "
            f"as in `a.pdf, page {n}; read by OCR`." + unmarked(excerpts[n])
            for n in sorted(drawn)
        )
        assert issues == expected_issues


PDF_SHORT = (
    "`annual.pdf` page 1 was read by OCR, so its figures may be misread: check each figure "
    "taken from it against the original's arithmetic or another page, then add `; read by OCR` "
    "as its own item after the citation in the Basis line or Source cell, as in "
    "`annual.pdf, page 1; read by OCR`."
)
PDF_EXTENDED = PDF_SHORT + unmarked("Basis: annual.pdf, page 1")


@pytest.mark.parametrize("saved", [PDF_SHORT, PDF_EXTENDED], ids=["short", "extended"])
def test_a_retained_run_rebuilds_its_second_request_byte_for_byte(
    tmp_path, monkeypatch: pytest.MonkeyPatch, saved: str
) -> None:
    """The second request carries the first review's feedback, and a resume compares the whole
    request: the OCR issue is rebuilt in the form the first review saved, short or extended."""
    prepared, task, context = good_task(tmp_path, "CP-2")
    pdf = _blank_image_pdf(1000, 700)
    task = dataclasses.replace(task, sources={**task.sources, "annual.pdf": pdf})
    text = answer(context, list(prepared.plan.layout.routes))
    sha = hashlib.sha256(pdf).hexdigest()
    text = text.replace("## Sources\n\n", f"## Sources\n\n- annual.pdf {sha}\n", 1)
    unmarked_raw = text.replace("Basis: annual.txt, page 2", "Basis: annual.pdf, page 1").encode()
    marked_raw = unmarked_raw.replace(b"annual.pdf, page 1", b"annual.pdf, page 1; read by OCR")
    assert marked_raw != unmarked_raw
    _mock_ocr(monkeypatch, CHART_OCR)
    run = tmp_path / "hand"
    run.mkdir()
    real = cpos_launch.checker(prepared.layout)

    def first_run(current, response: bytes) -> tuple[str, ...]:
        """The checker as a run saved before this change: attempt one's issue is `saved`."""
        return (saved,) if current.attempt == 1 else real(current, response)

    def execute(current) -> bytes:
        return unmarked_raw if current.attempt == 1 else marked_raw

    cpos._handoff(task, run, execute, first_run, 2)
    (folder,) = (run / "requests" / "CP-2").iterdir()
    second = (folder / "2.request.json").read_bytes()
    assert json.loads(second)["feedback"][-1] == saved

    def refuse(_task) -> bytes:
        pytest.fail("every attempt is retained: nothing is asked again")

    got = cpos._handoff(task, run, refuse, real, 2)
    assert got == (marked_raw, f"requests/CP-2/{folder.name}/2.response.md")
    assert (folder / "2.request.json").read_bytes() == second
