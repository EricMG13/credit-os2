"""Quality loop F-DLV1-017: an `.xlsx` that cannot be opened is not called a template workbook."""

from __future__ import annotations

import re
from datetime import date

import pytest

from deploy_workflow import portfolio_workbook as pw


@pytest.mark.parametrize("module", ["CP-0", "CP-3", "CP-6"])
def test_unreadable_xlsx_not_called_template(module: str) -> None:
    run_date = date(2025, 3, 31)
    found = pw.check(
        {"prices.xlsx": b"not a zip"}, pathway="credit_snapshot", declared=False, run_date=run_date
    )
    text = pw.instructions(found, module, run_date)
    assert "prices.xlsx" in text and re.search(r"cannot (be )?read", text), text
    assert "is a workbook in the layout of the portfolio template" not in text
    assert "checked it against the template" not in text
