"""Quality loop F-ENG1-003: TRUE/FALSE and Excel error cells in an `rv_quotes` workbook are
refused. Synthetic quote with the thirteen contracted columns.
"""

from __future__ import annotations

import io

import pytest
from openpyxl import Workbook

from deploy_vii.inputs.rv_quotes import COLUMNS, validate_rv_bytes

ROW: dict[str, object] = {
    "provider": "Dealer A",
    "as_of": "2026-10-30",
    "issuer": "Example Issuer",
    "facility_id": "TLB-2030",
    "instrument": "Term Loan B due 2030",
    "quote_kind": "observed",
    "price": "99.5",
    "currency": "USD",
}


def _workbook(changes: dict[str, object]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "rv_quotes"
    sheet.append(list(COLUMNS))
    row = ROW | changes
    sheet.append([row.get(name) for name in COLUMNS])
    for cell in sheet[2]:
        if cell.data_type == "s":
            cell.number_format = "@"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("column", "value", "address"),
    [("price", True, "G2"), ("provider", True, "A2"), ("note", "#N/A", "M2")],
)
def test_boolean_and_error_cells_refused(column: str, value: object, address: str) -> None:
    assert validate_rv_bytes("quotes.xlsx", _workbook({})).ok  # control: the clean row passes
    result = validate_rv_bytes("quotes.xlsx", _workbook({column: value}))
    assert not result.ok, f"{column}={value!r} passes the self-check"
    assert address in [issue.cell for issue in result.issues]
