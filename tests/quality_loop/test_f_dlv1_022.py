"""Quality loop F-DLV1-022: a bound on the Sector RV inspection does not refuse a workbook that is
not an RV workbook. Synthetic workbook; the member bound is patched low rather than approached.
"""

from __future__ import annotations

import io

import pytest
from openpyxl import Workbook

from deploy_workflow import sector_rv_refresh as srv


def test_oversize_non_rv_xlsx_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Date", "Note"])
    sheet.append(["2025-03-31", "an ordinary issuer schedule"])
    out = io.BytesIO()
    book.save(out)
    monkeypatch.setattr(srv, "MAX_ZIP_MEMBERS", 3)
    found = srv.inspect_sources(
        {"other.xlsx": out.getvalue()}, case_kind="private", refresh_configured=False
    )
    assert found.workbooks == ()
