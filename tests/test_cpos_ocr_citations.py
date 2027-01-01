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
    (issue,) = cpos_launch._ocr_citation_issues(task, line)
    assert issue.startswith(f"{ISSUE} Unmarked citations: line ") and issue.endswith(").")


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
    for row in (
        f"| read by OCR | Net debt | 4,003.0 | {NAME}, page 2 |",
        f"| Net debt | 4,003.0 | {NAME}, page 2 | Other.pdf, page 1; read by OCR |",
    ):
        assert cpos_launch._ocr_citation_issues(task, row) == expected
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
    for tbl in (table, table.replace("a.pdf", "`a.pdf`")):
        assert cpos_launch._ocr_citation_issues(task, tbl) == (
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
        assert [i.split(" Unmarked citations:")[0] for i in issues] == [
            f"`a.pdf` page {n} was read by OCR, so its figures may be misread: check each "
            "figure taken from it against the original's arithmetic or another page, then add "
            "`; read by OCR` as its own item after the citation in the Basis line or Source cell, "
            f"as in `a.pdf, page {n}; read by OCR`."
            for n in sorted(drawn)
        ]


def test_ocr_added_filter_decorative_vs_quant_variants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dec_ar = ("Air Canada Corporate Presentation", "Cover 4 Divider 8", "Annual Report 2025")
    decorative = [("Annual Report 2025", o) for o in (*dec_ar, "HQ Mühlenplatz 9 Lucerne 2")]
    decorative += [("Allwyn AG Q2 2026 Results 27 August 2026", "O2 2026 Results 2/ August 2026")]
    decorative += [("Allwyn AG Q1 2026 Presentation", "QO1 2026 Presentation"), ("S", "try 2")]
    decorative += [("Altice France Q2 2026 Results August 26, 2026", "2026 sFR")]
    for native, ocr_text in decorative:
        page = f"{native}\n\n[{preparation.OCR_ADDED_MARK}: ok]\n{ocr_text}"
        assert cpos_launch._ocr_added_has_new_figure(page) is False, ocr_text
        handoff._PAGE_TEXT.clear()
        _mock_ocr(monkeypatch, ocr_text)
        pdf = _blank_image_pdf(1000, 700, text=native)
        assert cpos_launch._ocr_pages(SimpleNamespace(prior_issues=None, sources={NAME: pdf})) == {}

    s = ["EBITDA5mm", "debt€5", "USD5", "5 BRL", "R$5", "Cash \uffe55", "Margin +5 pp"]
    s += ["5 usd", "Fr. 5", "5 $m", "5 US$m", "5 £bn", "5 kEUR", "5 MEUR", "5 percent", "5 turns"]
    s += ["Debt 5 bln", "5 pts", "5 p.a.", "5 SFr", "5 Fr."]
    hdrs = ("Net leverage (x)", "H ($m)", "H (EURm)", "H (in $m)", "DSCR", "LTV", "Tier")
    hdrs += ("($ millions)", "(€ millions)", "(£ bn)", "(in $ millions)", "(USD in millions)")
    q = [("Annual Report 2025", CHART_OCR), ("Target 25%", "Coupon 1,25%"), ("Note 5", "-5")]
    q += [("Ref €1.250 and 5m", "Debt €1.250,5m"), ("Footer page 1", "Margin .5")]
    q += [("EBITDA ($bn)\nPage 1", "Q1 4\nQ2 6\nQ3 7\nQ4 9"), ("Page 12", "FCF \u201312")]
    q += [("Ref ID 1234", "Debt 1,234"), ("Ref 042", "Debt 42"), ("Ref 8%", "Coupon 6 3/8%")]
    q += [("Tax 7%", "Coupon 5-7%"), ("Page 250", "Debt 1 250"), ("Page 5", "EBITDA 5")]
    q += [(f"{h}\n2025", "4") for h in hdrs] + [("Summary", o) for o in s]
    q += [("Q2 2025 and FY 2026", "O2 2026")] + [("Q1 2026", f"{x}2 2026") for x in ("O", "Q")]
    q += [("Q2 2026", f"{p} 2026") for p in ("USD O2", "OO2", "QQ2", "OQ2")]
    n1 = "Margin 15%; Debt $80; Leverage 13x; Rate 11.0%; US$50; Sales 11bn; Line 8"
    q += [("Code 07", "EBITDA 7"), (n1, "5% $8 3x 1.0% US$5 1bn -5% ($5m) \u22125 5 EUR")]
    for native, ocr_text in q:
        page = f"{native}\n\n[{preparation.OCR_ADDED_MARK}: ok]\n{ocr_text}"
        assert cpos_launch._ocr_added_has_new_figure(page) is True, ocr_text
    assert cpos_launch._ocr_added_has_new_figure(f"N\n\n[{preparation.OCR_ADDED_MARK}: bad\nCover")


def test_ocr_diagnostics_and_whole_doc_inventory(
    monkeypatch: pytest.MonkeyPatch, task: SimpleNamespace
) -> None:
    chk = cpos_launch._ocr_citation_issues
    assert cpos_launch._bounded_citation_snippet("`a.pdf`,\npage 2", 0, None) == "a.pdf, page 2"
    (issue,) = chk(task, f"## Findings\n\n### Key findings\nBasis: {NAME}, pages 1-3.\n")
    assert f"Unmarked citations: line 4 ({NAME}, pages 1-3)." in issue
    assert "`Annual Report" not in issue.split("Unmarked citations:")[1]
    long_name = "Very Long Issuer Annual Financial Statements Report 2025 Final.pdf"
    t_long = SimpleNamespace(prior_issues=None, sources={long_name: task.sources[NAME]})
    tail = chk(t_long, f"Basis: {long_name}, page 2.")[0].split("Unmarked citations: ")[1]
    assert "`" not in tail and tail.endswith("...).") and len(tail) <= 72
    assert ", +2 more." in chk(task, "\n".join(f"Basis: {NAME}, page 2." for _ in range(5)))[0]
    task.prior_issues = (ISSUE,)
    exp = f"{ISSUE} Unmarked citations: line 1 ({NAME}, page 2)."
    assert chk(task, f"Basis: {NAME}, page 2.") == (exp,)

    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    fp = _text_stream(FOOTER)
    t_short = SimpleNamespace(prior_issues=None, sources={"a.pdf": _make_pdf([fp, b""])})
    hdr, pg = "| S | V | C |\n| --- | --- | --- |\n", "a.pdf, pages 1–5"
    s00 = f"{hdr}| S00 | Search corpus | {pg} |\n"
    sup = f"{hdr}| Supplied issuer documents and prior analyses | 9M 2025 | {pg} |\n"
    f_h3, sl = "## Findings\n\n### ", "### Search log\n\n"
    h_log, h_cap = f"## Findings\n\n{sl}", f"{f_h3}Capital structure\n\n"
    assert len(chk(t_short, f"{h_log}{s00.replace(pg, 'a.pdf, pages 1-2')}")) == 1
    t5 = SimpleNamespace(prior_issues=None, sources={"a.pdf": _make_pdf([fp, fp, b"", fp, fp])})
    assert chk(t5, f"{h_log}{s00}") == () and chk(t5, f"{f_h3}Search coverage\n\n{sup}") == ()
    dr_h = f"{f_h3}Analytical appendix — complete canonical registers\n\n"
    assert chk(t5, f"{dr_h}#### Search and disconfirmation record\n\n{s00}") == ()
    claims = ["4m", "4b", "4k", "4 tn", "4 mln", "4 mio", "4 bln", "4 pct", "4 percent", "4.5 x"]
    claims += ["4 basis points", "4 times", "4 US$", "Fr. 4", "EURm 4", "4,003", "4.2", "$4m"]
    claims += ["Basis: ok", "**Basis:** ok", "basis: ok"]
    h3s = ("Key findings", "Bottom line", "Analytical appendix", "Source coverage and period fit")
    h_subs = ("Source coverage and period fit", "Analytical appendix\n\n#### Key findings")
    h_subs += ("Search log\n\n##### Search log", *(f"{h3}\n\n#### Search log" for h3 in h3s))
    bad_docs = [f"{h_log}{s00.replace('1–5', '1–3')}", *(f"{f_h3}{h}\n\n{s00}" for h in h_subs)]
    bad_docs += [f" ## Sources\n\n{sl}{s00}", f"{h_log}{s00.replace('S00', '**S00**')}"]
    bad_docs += [f"{h_cap}| D | Pages searched |\n| --- | --- |\n| USD 4m | {pg} |"]
    sup_r = f"{h_log}{hdr}| Supplied issuer documents"
    bad_docs += [f"{h_log}{s00.rstrip()} ; a.pdf, page 3 |\n", f"{sup_r} extra | ok | {pg} |\n"]
    bad_docs += [f"## Sources\n\n{s00}", *(f"{sup_r} | {c} | {pg} |\n" for c in claims)]
    bad_docs += [f"## Sources\n\n```\n## Findings\n{sl}```\n\n{s00}"]
    bad_docs += [f"{f_h3}Key findings\n\n<!--\n{sl}-->\n\n{s00}"]
    for bad in bad_docs:
        assert len(chk(t5, bad)) == 1, bad


def test_ocr_sweep_exemption_covers_search_scope_and_keeps_strict_bounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_ocr(monkeypatch, "Net debt 4,003.0 2025\n")
    fp = _text_stream(FOOTER)
    t5 = SimpleNamespace(prior_issues=None, sources={"a.pdf": _make_pdf([fp, fp, b"", fp, fp])})
    chk = cpos_launch._ocr_citation_issues
    hdr, pg = "| Item | Scope | Source |\n| --- | --- | --- |\n", "a.pdf, pages 1–5"
    row = f"| S01 | Full-document scan | {pg} |\n"
    app = "## Findings\n\n### Analytical appendix — complete canonical registers\n\n"
    cov_row = f"| Supplied issuer reports | Full corpus | {pg} |\n"
    exempt_docs = [
        f"## Findings\n\n### Source coverage and gaps\n\n{hdr}{cov_row}",
        *(
            f"{app}#### {h4}\n\n{hdr}{row}"
            for h4 in (
                "Search record",
                "Evidence search record",
                "Search and source coverage",
                "Evidence search and scope ledger",
                "Search record and source reconciliation",
                "Evidence coverage and data gate",
                "T2 Effective-source register",
                "T2 — Effective source register",
                "T4.1 — Source register",
            )
        ),
        f"{app}#### T6 Evidence trace\n\n{hdr}| Search record | Full-document scan | {pg} |\n",
    ]
    for doc in exempt_docs:
        assert chk(t5, doc) == (), doc

    bad_docs = [
        f"{app}#### T6 Evidence trace\n\n{hdr}| E15 | Claimed trace | {pg} |\n",
        f"{app}#### Evidence register\n\n{hdr}{row}",
        f"## Gaps\n\n{hdr}| Search record | Missing item | {pg} |\n",
        f"## Sources\n\n{hdr}| Search record | Source item | {pg} |\n",
        f"{app}#### Search log\n\n{hdr}{row}",
        f"{app}#### Search record\n\n{hdr}| S01 | Partial scan | a.pdf, pages 1–3 |\n",
        f"{app}#### Search record\n\n{hdr}| S01 | Basis: direct scan | {pg} |\n",
        f"{app}#### Search record\n\n{hdr}| S01 | Debt $4m | {pg} |\n",
        f"{app}#### Search record\n\n{hdr}| S01 | Leverage 4.2 | {pg} |\n",
        f"{app}#### T2 Effective source register\n\n{hdr}| S01 | Debt $4m | {pg} |\n",
        f"{app}#### T2 Effective source register\n\n{hdr}| S01 | Leverage 4.2 | {pg} |\n",
    ]
    for bad in bad_docs:
        assert len(chk(t5, bad)) == 1, bad
