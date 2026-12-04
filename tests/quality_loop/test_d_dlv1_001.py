"""D-DLV1-001, edges beside the answer key (`test_f_dlv1_002.py`): Model row names and column
headings are module text too, rows drawn alike stay apart, and cells without a reference are
untouched. SYNTHETIC: the invented "Northbridge" case with registers appended to its CP-1 handoff.
"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

import credit_snapshot_case as cs
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

REGISTERS = (
    "\n### T4.10 Operating KPIs\n\n"
    "| KPI | FY2025 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |\n"
    "| Orders shipped (CP-1D) | 240 | units | Audited count. | |\n"
    "| Churn per NBG_annual_2025.pdf | 11 | units | Per CP-1D. | |\n"
    "| Returns per NBG_interim_2025.pdf | 12 | units | Audited count. | |\n"
)


def _debt(text: str) -> str:
    """The fixture's debt register with a module code in a heading and a reference in a cell."""
    for old, new in (
        ("Annual Amortisation |", "Held (CP-1D) |"),
        ("| First lien | Senior secured | USD", "| Secured. Per NBG_x.pdf, page 3. | A | USD"),
    ):
        assert old in text
        text = text.replace(old, new, 1)
    return text


def _sheets(tmp_path: Path, cp1: str) -> tuple[Any, list[dict[str, Any]]]:
    """The saved workbook's Model sheet and Sources rows, with `cp1` as the Model's CP-1."""
    built = cs.build_case(tmp_path / "workspace", cs.CASES["full"])
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    handoffs = {**snapshot.model_handoffs, "CP-1": cp1.encode()}
    book = load_workbook(BytesIO(writer.workbook_bytes(replace(snapshot, model_handoffs=handoffs))))
    rows = iter(book["Sources"].values)
    header = next(rows)
    return book["Model"], [dict(zip(header, row, strict=True)) for row in rows]


def test_model_labels_are_reader_text_and_rows_stay_apart(tmp_path: Path) -> None:
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    model, sources = _sheets(tmp_path, _debt(text) + REGISTERS)
    shown = [c.value for row in model.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [t for t in shown if "CP-1D" in t or ".pdf" in t]
    assert "Orders shipped (Earnings quality)" in shown
    assert "Held (Earnings quality)" in shown
    assert "Secured." in shown  # a reference-bearing cell keeps its own words
    assert "Audited count." in shown  # a cell without a reference is as written

    figures = {
        r["Row"]: model[r["Cell"]]
        for r in sources
        if r["Sheet"] == "Model" and r["Block"] == "Operating KPIs" and r["Column"] == "FY2025"
    }
    churn = figures["Churn per NBG_annual_2025.pdf"]
    returns = figures["Returns per NBG_interim_2025.pdf"]
    assert (churn.value, returns.value) == (11, 12)
    assert churn.row != returns.row
    assert figures["Orders shipped (CP-1D)"].value == 240
    written = {r["Handoff text"] for r in sources if r["Column"] == "As written"}
    assert "Secured. Per NBG_x.pdf, page 3." in written


CITED_LABELS = (
    "\n### T4.10 Operating KPIs\n\n"
    "| KPI | FY2025 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |\n"
    "| Backlog (annual report p. 14) | 900 | units | Audited count. | |\n"
    "| Headcount (annual report p. 52) | 1,200 | units | Audited count. | |\n"
    "| Backlog (annual report p. 15) | 901 | units | Audited count. | |\n"
    "| Backlog | 902 | units | Audited count. | |\n"
    "| Churn per NBG_annual_2025.pdf | 11 | units | Audited count. | |\n"
    "| NBG_annual_2025.pdf, page 7 | 21 | units | Audited count. | |\n"
    "| NBG_interim_2025.pdf p. 2 | 22 | units | Audited count. | |\n"
    "\n### T4.4 Income statement\n\n"
    "| Metric Name | FY2025 |\n| --- | --- |\n| Order intake | 55 |\n"
    "\n### T4.9 Calculations\n\n"
    "| Metric Name | Period | Calculated Value |\n| --- | --- | --- |\n"
    "| Order intake | FY2025 | Per NBG_annual_2025.pdf, page 3. |\n"
)


def test_a_cited_row_name_keeps_its_own_words_and_stays_distinct(tmp_path: Path) -> None:
    model, sources = _sheets(tmp_path, CITED_LABELS)
    names = {
        (r["Block"], r["Row"]): model[r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model" and r["Column"] == "Row label"
    }
    kpis = {raw: shown for (block, raw), shown in names.items() if block == "Operating KPIs"}
    assert kpis == {
        "Backlog": "Backlog",
        "Backlog (annual report p. 14)": "Backlog (2)",
        "Backlog (annual report p. 15)": "Backlog (3)",
        "Headcount (annual report p. 52)": "Headcount",
        "Churn per NBG_annual_2025.pdf": "Churn",
        "NBG_annual_2025.pdf, page 7": "Unnamed row, name on Sources",
        "NBG_interim_2025.pdf p. 2": "Unnamed row, name on Sources (2)",
    }
    financials = {
        raw: shown for (block, raw), shown in names.items() if block == "Source financials"
    }
    assert financials["Order intake"] == "Order intake"
    assert financials["Order intake (Per NBG_annual_2025.pdf, page 3.)"] == "Order intake (2)"
    assert not [t for t in names.values() if snap.contains_reference(t)]
