"""D911 workbook answer key for the synthetic Northbridge case."""

from __future__ import annotations

import re
from dataclasses import replace
from io import BytesIO
from zipfile import ZipFile

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from test_qa_s7_recommendation_review import LOGGER, _handoffs

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow.recommendation_review import review_handoffs
from react_frontend.deliverables import _run_fingerprint

REVIEW_FORMULAS = (
    (
        '=IF(Snapshot!$AC$6="","",IF(Snapshot!$AC$6="n/a","",'
        'IF(Snapshot!$AR$6<>"","confirmed","proposed · to review")))'
    ),
    '=IF(Snapshot!$AO$27="","",IF(Snapshot!$AU$27<>"","confirmed","proposed · to review"))',
)
ORIGINAL_FORMULAS = (
    (
        '=IF(Snapshot!$AC$6="","",IF(Snapshot!$AC$6="n/a","",'
        'IF(Snapshot!$AR$6<>"","confirmed","proposed")))'
    ),
    '=IF(Snapshot!$AO$27="","",IF(Snapshot!$AU$27<>"","confirmed","proposed"))',
)
STATUS = ("AG6", "AG7", "AG8", "AS27", "AS29", "AS31", "AS33", "AS35")
LIQUIDITY_FIGURES = ("Liquidity scored 2 of 5", "11 months to empty, from the Liquidity module")
MATURITY_FIGURES = (
    (
        "Maturity profile scored 1 of 5; dated debt due within 24 months 4,000.0 GBP m, "
        "from the Refinancing & LME module"
    ),
    "Beginning accessible liquidity 3,550.1 GBP m, from the Liquidity module",
)
SNAPSHOT_REFERENCE = re.compile(r'"(?:[^"]|"")*"|Snapshot!(\$[A-Z]+\$\d+)(?::(\$[A-Z]+\$\d+))?')


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    root = tmp_path_factory.mktemp("d911")
    handoffs = dict(cs.ALL_MODULES)
    for module, text in _handoffs(liquidity=2, runway="11").items():
        path = root / f"{module}.md"
        path.write_text(text, encoding="utf-8")
        handoffs[module] = path
    built = cs.build_case(root, replace(cs.CASES["full"], handoffs=handoffs))
    return snap.load_run(built.folder, built.stores.both())


def _workbook(snapshot):
    return load_workbook(BytesIO(writer.workbook_bytes(snapshot)))


@pytest.fixture(scope="module")
def disputed(run):
    return _workbook(snap.gather(run))


def _formulas(book):
    return tuple(book["Snapshot"][address].value for address in ("AG6", "AS27"))


def _maturity_case(run, liquidity=3):
    handoffs = _handoffs(
        liquidity=liquidity, runway="11", maturity=1, near="1,500.0", late="2,500.0"
    )
    return replace(run, handoffs=run.handoffs | {m: text.encode() for m, text in handoffs.items()})


def _comment_text(cell):
    return cell.comment.text if cell.comment is not None else None


def _status_comments(book):
    return {
        (block, row): _comment_text(book[sheet][address])
        for sheet, address, kind, block, row, column, *_ in book["Sources"].iter_rows(
            min_row=2, values_only=True
        )
        if sheet == "Snapshot"
        and kind == "formula"
        and column == "Status"
        and block in ("Recommendation", "Capital structure")
    }


@pytest.mark.parametrize(
    ("case", "figures"),
    [
        ("liquidity", LIQUIDITY_FIGURES),
        ("maturity", MATURITY_FIGURES),
        ("both", LIQUIDITY_FIGURES + MATURITY_FIGURES),
    ],
)
def test_d667_status_comments_show_the_written_contradiction_figures(run, case, figures):
    if case != "liquidity":
        run = _maturity_case(run, liquidity=2 if case == "both" else 3)
    comments = _status_comments(_workbook(snap.gather(run)))
    assert sum(block == "Recommendation" for block, _ in comments) == 3
    assert sum(block == "Capital structure" for block, _ in comments) == 5
    assert list(comments.values()) == ["\n".join(figures)] * 8
    review = review_handoffs(run.handoffs, run.as_of)
    page_figures = tuple(figure for item in review.contradictions for figure in item.figures)
    assert all(comment.splitlines() == list(page_figures) for comment in comments.values())


def test_d911_maturity_only_contradiction_labels_both_status_formulas(run):
    assert _formulas(_workbook(snap.gather(_maturity_case(run)))) == REVIEW_FORMULAS


def test_d911_maturity_window_overflow_keeps_original_formulas(run, caplog):
    run = replace(_maturity_case(run), as_of="9998-01-01")
    assert _formulas(_workbook(snap.gather(run))) == ORIGINAL_FORMULAS
    (record,) = [r for r in caplog.records if r.name == LOGGER]
    assert "did not run" in record.getMessage()
    assert "year 10000 is out of range" in record.getMessage()


def test_d911_disputed_status_branches(disputed):
    portfolio, facility = _formulas(disputed)
    assert (portfolio, facility) == REVIEW_FORMULAS
    blank, unavailable, confirmed, proposed = (portfolio.split('"')[i] for i in (3, 7, 11, 13))
    assert (blank, unavailable, proposed, confirmed) == (
        "",
        "",
        "proposed · to review",
        "confirmed",
    )
    # Only a portfolio proposal can emit n/a. A facility proposal emits a recommendation or blank.
    blank, confirmed, proposed = (facility.split('"')[i] for i in (3, 7, 9))
    assert (blank, proposed, confirmed) == ("", "proposed · to review", "confirmed")


def test_d911_disputed_status_fits_two_lines(disputed):
    sheet = disputed["Snapshot"]
    assert len("proposed · to review") == 20
    for address in STATUS:
        cell = sheet[address]
        region = next(r for r in sheet.merged_cells.ranges if address in r)
        widths = [
            sheet.column_dimensions[get_column_letter(col)].width
            for col in range(region.min_col, region.max_col + 1)
        ]
        height = sum(
            sheet.row_dimensions[row].height or sheet.sheet_format.defaultRowHeight
            for row in range(region.min_row, region.max_row + 1)
        )
        assert widths == [4.5, 4.5]
        assert (cell.font.name, cell.font.sz, cell.font.bold) == ("Arial", 9, False)
        assert cell.alignment.wrap_text is True
        assert region.max_row - region.min_row + 1 == (1 if address.startswith("AG") else 2)
        assert height >= 27, (address, height)


def _normalise_formula(formula, addresses):
    def reference(match):
        if match[1] is None:  # Leave Excel string literals alone.
            return match[0]
        cells = [addresses[match[i].replace("$", "")] for i in (1, 2) if match[i]]
        return "Snapshot!" + ":".join(re.sub(r"([A-Z]+)(\d+)", r"$\1$\2", c) for c in cells)

    return SNAPSHOT_REFERENCE.sub(reference, formula)


def _unlisted_cells(book, listed):
    return {
        sheet.title: [
            (cell.column, cell.value, cell.number_format)
            for row in sheet.iter_rows()
            for cell in row
            if cell.value is not None and cell.coordinate not in listed[sheet.title]
        ]
        for sheet in book
        if sheet.title != "Sources"
    }


def test_d911_only_eight_status_cells_and_their_source_copies_change(run, disputed):
    original = _workbook(replace(snap.gather(run), proposal_label="proposed"))
    assert original.sheetnames == disputed.sheetnames
    before = original["Sources"].iter_rows(min_row=2, values_only=True)
    after = disputed["Sources"].iter_rows(min_row=2, values_only=True)
    rows = list(zip(before, after, strict=True))
    listed_before = {sheet: set() for sheet in original.sheetnames}
    listed_after = {sheet: set() for sheet in disputed.sheetnames}
    addresses = {new[1]: old[1] for old, new in rows if new[0] == "Snapshot"}
    changed_cells, changed_copies = set(), set()
    assert [c.value for c in original["Sources"][1]] == [c.value for c in disputed["Sources"][1]]
    for row_number, (old, new) in enumerate(rows, start=2):
        sheet, address, kind, block, _, column = new[:6]
        assert (old[0], *old[2:9], *old[10:]) == (sheet, *new[2:9], *new[10:])
        old_cell, new_cell = original[sheet][old[1]], disputed[sheet][address]
        assert old_cell.number_format == new_cell.number_format
        if sheet != "Snapshot" or address not in STATUS:
            assert _comment_text(old_cell) == _comment_text(new_cell), (block, new[4], column)
        listed_before[sheet].add(old[1])
        listed_after[sheet].add(address)
        if kind != "formula":
            assert (old[9], old_cell.value) == (new[9], new_cell.value)
            continue
        assert old[9] == old_cell.value
        assert new[9] == new_cell.value
        formula = _normalise_formula(new_cell.value, addresses)
        if formula != old_cell.value:
            assert (sheet, column) == ("Snapshot", "Status")
            assert block in ("Recommendation", "Capital structure")
            assert formula == old_cell.value.replace('"proposed"', '"proposed · to review"')
            changed_cells.add(address)
            changed_copies.add(row_number)
    assert changed_cells == set(STATUS)
    assert len(changed_cells) == len(changed_copies) == 8
    assert _unlisted_cells(original, listed_before) == _unlisted_cells(disputed, listed_after)


def _xlsx_payload(data):
    # ZIP member timestamps and the two OOXML save times depend on the clock.
    with ZipFile(BytesIO(data)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    parts["docProps/core.xml"] = re.sub(
        rb"(<dcterms:(?:created|modified)[^>]*>)[^<]+", rb"\1", parts["docProps/core.xml"]
    )
    return parts


def test_d911_no_contradiction_matches_the_default_snapshot_bytes(run):
    snapshot = snap.gather(_twelve_months(run))
    fields = {name: value for name, value in vars(snapshot).items() if name != "proposal_label"}
    control = snap.Snapshot(**fields)
    assert control.proposal_label == "proposed"
    assert _xlsx_payload(writer.workbook_bytes(snapshot)) == _xlsx_payload(
        writer.workbook_bytes(control)
    )


def test_d911_twelve_months_keeps_status_rows_on_one_line(run):
    run = _twelve_months(run)
    # Keep the adjacent shareholder and portfolio names from wrapping independently of Status.
    company = re.sub(rb"(?m)^\| Public shareholders \|.*\n", b"", run.handoffs["CP-1A"])
    references = [
        (replace(ref, name=ref.key.upper()), portfolio) for ref, portfolio in run.references
    ]
    run = replace(run, references=references, handoffs=run.handoffs | {"CP-1A": company})
    sheet = _workbook(snap.gather(run))["Snapshot"]
    for address in ("AG6", "AG7", "AG8"):
        row = sheet[address].row
        height = sheet.row_dimensions[row].height or sheet.sheet_format.defaultRowHeight
        assert height < 27, (address, height)
    for row in range(27, 32):
        address = f"AS{row}"
        assert sheet[address].data_type == "f", address
        region = next(r for r in sheet.merged_cells.ranges if address in r)
        assert region.min_row == region.max_row == row, address


def _twelve_months(run):
    handoffs = dict(run.handoffs)
    handoffs["CP-2D"] = handoffs["CP-2D"].replace(
        b"| Months to Empty | 11 |", b"| Months to Empty | 12 |"
    )
    return replace(run, handoffs=handoffs)


@pytest.mark.parametrize("case", ["twelve months", "no liquidity handoff", "fair score"])
def test_d911_original_formula_when_no_contradiction(run, case, caplog):
    if case == "no liquidity handoff":
        run = replace(run, handoffs={m: raw for m, raw in run.handoffs.items() if m != "CP-2D"})
    elif case == "fair score":
        handoffs = dict(run.handoffs)
        handoffs["CP-2"] = _handoffs(liquidity=3, runway="11")["CP-2"].encode()
        run = replace(run, handoffs=handoffs)
    else:
        run = _twelve_months(run)
    book = _workbook(snap.gather(run))
    assert _formulas(book) == ORIGINAL_FORMULAS
    comments = _status_comments(book)
    assert len(comments) == 8
    assert all(comment is None for comment in comments.values())
    review_logs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    if case == "no liquidity handoff":
        assert len(review_logs) == 1
        assert "did not run" in review_logs[0] and "CP-2D" in review_logs[0]
    else:
        assert not review_logs


@pytest.mark.parametrize("damage", ["bad as-of date", "invalid UTF-8"])
def test_d911_unreadable_review_inputs_keep_original_formula(run, damage, caplog):
    if damage == "bad as-of date":
        run = replace(run, as_of="invalid")
    else:
        run = replace(run, handoffs=run.handoffs | {"CP-2D": b"\xff"})
    assert _formulas(_workbook(snap.gather(run))) == ORIGINAL_FORMULAS
    review_logs = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert len(review_logs) == 1
    assert "did not run" in review_logs[0]


def test_d911_cache_fingerprint_includes_liquidity_handoff(run):
    twelve = _twelve_months(run)
    assert twelve.handoffs["CP-2D"] != run.handoffs["CP-2D"]
    assert _run_fingerprint(run) != _run_fingerprint(twelve)
