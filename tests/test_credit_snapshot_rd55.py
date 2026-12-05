"""Answer keys for ruling RD55 (a) and (b), written from the ruling text and the fixture handoffs.

(a) CS-R7 last bullet and CS-R8: the Model's Credit metrics block names its base once, in a sub-line
directly under its head, and the three memo rows on Structuring EBITDA carry their base in their
label, so no two rows of the block share a label.
(b) RD17 and AGENTS.md (preserve limitations): the saved pro forma figures' `Basis and limitation`
text reaches the workbook exactly as written, whether or not `Capital structure totals` is
readable, and the figure's Reporting unit and As-of date stay on its trace.

Expected texts are typed from the ruling and from `handoffs/CP-1-interim.md`, line 79.
"""

from __future__ import annotations

import dataclasses
import io
from collections import Counter

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

SUB_LINE = "on Adj. EBITDA; quarterly, YTD and prior YTD on trailing four quarters"
MEMO_LABELS = (
    "Total leverage on Structuring EBITDA",
    "Net leverage on Structuring EBITDA",
    "Interest cover on Structuring EBITDA",
)
ADJ_LABELS = ("Total leverage", "Net leverage", "Interest cover")

# handoffs/CP-1-interim.md line 79, typed
BASIS = "Reported EBITDA of FY2025 over interest pro forma for the refinancing."
FIGURES = (("Pro forma interest", "72.0"), ("Pro forma interest cover", "4.28"))
UNIT, AS_OF, SECTION, LINE = "GBP millions", "2025-12-31", "Pro forma interest and cover", 79
TABLE = (
    "### Pro forma interest and cover\n\n"
    "| Pro forma interest | Pro forma interest cover | As of | Reporting unit |"
    " Basis and limitation |\n"
    "|---|---|---|---|---|\n"
    f"| 72.0 | 4.28 | 2025-12-31 | GBP millions | {BASIS} |\n\n"
)

_ALL = {**cs.CASES, **cs.MODEL_CASES}


def workbook(case, root):
    built = cs.build_case(root, case)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    return load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))


@pytest.fixture(scope="module", params=sorted(_ALL))
def model_book(request, tmp_path_factory):
    return workbook(_ALL[request.param], tmp_path_factory.mktemp(request.param))


NOTICE = "Not available for this run."  # a block's gap line, not a row label
HEADS = ("Income statement", "Cash flow", "Balance sheet", "Assumptions", "As reported")


def _block(labels):
    """(head row, labels of the rows under it) of the Credit metrics block, or None."""
    head = next((r for r, v in labels.items() if v == "Credit metrics"), None)
    if head is None:
        return None
    end = next((r for r, v in labels.items() if r > head and v in HEADS), max(labels) + 1)
    return head, [v for r, v in labels.items() if head < r < end and v != NOTICE]


def _label_column(ws):
    return {
        r: ws.cell(r, 1).value
        for r in range(1, ws.max_row + 1)
        if isinstance(ws.cell(r, 1).value, str)
    }


# --- RD55(a) -----------------------------------------------------------------


def test_credit_metrics_names_its_base_once_directly_under_its_head(model_book):
    labels = _label_column(model_book["Model"])
    heads = [r for r, v in labels.items() if v == "Credit metrics"]
    if not heads:
        pytest.skip("this case draws no Credit metrics block")
    assert len(heads) == 1
    assert labels.get(heads[0] + 1) == SUB_LINE
    assert [r for r, v in labels.items() if v == SUB_LINE] == [heads[0] + 1]


def test_no_two_credit_metrics_rows_share_a_label(model_book):
    labels = _label_column(model_book["Model"])
    found = _block(labels)
    if found is None:
        pytest.skip("this case draws no Credit metrics block")
    counts = Counter(found[1])
    assert {k: n for k, n in counts.items() if n > 1} == {}


def test_the_memo_rows_say_structuring_ebitda_and_the_adjusted_rows_keep_their_names(tmp_path):
    labels = _label_column(workbook(cs.MODEL_CASES["interim_adjusted"], tmp_path)["Model"])
    _, block = _block(labels)
    for label in (*MEMO_LABELS, *ADJ_LABELS, "LTM Structuring EBITDA"):
        assert block.count(label) == 1, label


# --- RD55(b) -----------------------------------------------------------------


def _sources(book):
    header, *rows = list(book["Sources"].values)
    return [dict(zip(header, values, strict=True)) for values in rows]


def _pro_forma_rows(book, figure):
    return [
        r
        for r in _sources(book)
        if r["Sheet"] == "Sources" and r["Section"] == SECTION and r["Row"] == figure
    ]


def _basis_rows(book):
    return [r for r in _sources(book) if r["Sheet"] == "Sources" and r["Handoff text"] == BASIS]


def test_the_handoff_holds_the_literal_pro_forma_line():
    lines = (cs.HANDOFFS / "CP-1-interim.md").read_text("utf-8").splitlines()
    assert lines[LINE - 1] == f"| 72.0 | 4.28 | {AS_OF} | {UNIT} | {BASIS} |"


def test_without_a_totals_block_each_pro_forma_figure_keeps_basis_unit_and_date(tmp_path):
    """`interim` has no T4.9 register: the Model draws 72.0 and 4.28 in `PF LTM`."""
    book = workbook(cs.MODEL_CASES["interim"], tmp_path)
    drawn = {
        r["Handoff text"]
        for r in _sources(book)
        if r["Sheet"] == "Model" and r["Section"] == SECTION and r["Kind"] == "copied"
    }
    assert drawn == {"72.0", "4.28"}
    basis = _basis_rows(book)
    assert len(basis) == 2, f"Sources holds {len(basis)} basis rows, want one per figure"
    for figure, _ in FIGURES:
        rows = [r for r in _pro_forma_rows(book, figure) if r["Handoff text"] == BASIS]
        assert len(rows) == 1, figure
        row = rows[0]
        assert (row["Kind"], row["Module"], row["Section"], row["Line"]) == (
            "copied",
            "CP-1",
            SECTION,
            LINE,
        )
        kept = {r["Handoff text"] for r in _pro_forma_rows(book, figure)}
        assert {UNIT, AS_OF} <= kept, (figure, kept)  # the trace keeps unit and date as written


def test_with_a_readable_totals_block_the_basis_stays_one_row_per_figure(tmp_path):
    """Control: `full` with the same table appended after the bridge chart data (T4.9 present)."""
    cp1 = (cs.HANDOFFS / "CP-1.md").read_text("utf-8")
    assert "### Chart data: EBITDA bridge" in cp1 and SECTION not in cp1
    patched = tmp_path / "CP-1.md"
    patched.write_text(
        cp1.replace("### Chart data: EBITDA bridge", TABLE + "### Chart data: EBITDA bridge", 1),
        "utf-8",
    )
    full = cs.CASES["full"]
    case = dataclasses.replace(full, handoffs={**full.handoffs, "CP-1": patched})
    book = workbook(case, tmp_path / "run")
    line = (
        patched.read_text("utf-8")
        .splitlines()
        .index(f"| 72.0 | 4.28 | {AS_OF} | {UNIT} | {BASIS} |")
        + 1
    )
    basis = _basis_rows(book)
    assert len(basis) == 2
    for row in basis:
        assert (row["Kind"], row["Module"], row["Section"], row["Line"]) == (
            "copied",
            "CP-1",
            SECTION,
            line,
        )
