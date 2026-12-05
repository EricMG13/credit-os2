"""T-DLV1-008-B05 (D-DLV1-013): an issuer weight summed over only some of the matched positions
must not be shown as the issuer's weight without saying a position has no weight figure.

Inputs: a synthetic CLO pack in the producer's three CSV files
(tools/synthetic_reference_portfolios.py; its Elm row writes a blank share), read by the reader an
admin upload goes through. Two loans of the issuer, weights 2.0 and blank, and one other name with
98.0, so the stated weights are read as percentages. The workbook is read back as a reader opens it.
"""

import io
import re

import credit_snapshot_case as cs
from openpyxl import load_workbook
from test_credit_snapshot import context, full, run_of

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow import reference_portfolios as rp
from tools import synthetic_reference_portfolios as synth

# A sentence that says a matched position is left out or has no weight figure.
QUALIFIED = re.compile(
    r"\b(1|one)\b[^.]{0,80}\bposition|position[^.]{0,80}\b(no|without)\b[^.]{0,20}weight"
    r"|not counted|left out|partial",
    re.IGNORECASE,
)


def _portfolio(second_share: str) -> rp.Portfolio:
    first, second, other = (dict(row) for row in synth.PACK_ROWS[:3])
    first |= {"Borrower Name": cs.ISSUER_NAME, "Share of Priced MV (%)": "2.0"}
    second |= {"Borrower Name": cs.ISSUER_NAME, "Share of Priced MV (%)": second_share}
    other |= {"Share of Priced MV (%)": "98.0" if second_share == "" else "97.0"}
    files = synth.pack_files([first, second, other])
    return rp.read_portfolio_files(files, reference=rp.CLO, stored_at=cs.clo_portfolio().stored_at)


def _matrix(portfolio: rp.Portfolio) -> tuple[object, list[str]]:
    """The CLO portfolio's `Weight (%)` cell of the written Matrix sheet, and all its text."""
    run = run_of(full(), context=context(), references=[(rp.CLO, portfolio)])
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snap.gather(run))))
    header = [c.value for c in book["Sources"][1]]
    rows = (
        dict(zip(header, (c.value for c in row), strict=True))
        for row in book["Sources"].iter_rows(min_row=2)
    )
    (at,) = [
        r["Cell"]
        for r in rows
        if (r["Sheet"], r["Block"], r["Row"], r["Column"])
        == ("Matrix", "Issuer weight", rp.CLO.name, "Weight (%)")
    ]
    sheet = book["Matrix"]
    text = [
        str(part)
        for row in sheet.iter_rows()
        for cell in row
        for part in (cell.value, cell.comment and cell.comment.text)
        if isinstance(part, str)
    ]
    return sheet[at].value, text


def test_partial_issuer_weight_is_qualified() -> None:
    # Control: both weights written (2.0 + 1.0), the whole weight, and nothing reads as partial.
    value, text = _matrix(_portfolio("1.0"))
    assert float(str(value)) == 3.0
    assert not [t for t in text if QUALIFIED.search(t)]

    portfolio = _portfolio("")
    weight = rp.issuer_weight(portfolio, borrower=cs.ISSUER_NAME)
    assert (weight.basis, weight.matched, weight.unweighted) == ("stated_weight", 2, 1)

    value, text = _matrix(portfolio)
    notes = [t for t in text if QUALIFIED.search(t)]
    assert value != 2.0 or notes, (
        f"Matrix shows Weight (%) = {value!r} for {rp.CLO.name} and says nothing about the "
        "matched position with no weight figure"
    )
