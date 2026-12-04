"""D-DLV1-001, edges beside the answer key (`test_f_dlv1_002.py`): Model row names and column
headings are module text too, rows drawn alike stay apart, and cells without a reference are
untouched. SYNTHETIC: the invented "Northbridge" case with registers appended to its CP-1 handoff.
"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO
from pathlib import Path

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


def test_model_labels_are_reader_text_and_rows_stay_apart(tmp_path: Path) -> None:
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    handoff = tmp_path / "CP-1.md"
    handoff.write_text(text, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": handoff})
    built = cs.build_case(tmp_path / "workspace", case)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    snapshot = replace(
        snapshot,
        model_handoffs={**snapshot.model_handoffs, "CP-1": (_debt(text) + REGISTERS).encode()},
    )

    book = load_workbook(BytesIO(writer.workbook_bytes(snapshot)))
    model = book["Model"]
    shown = [c.value for row in model.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [t for t in shown if "CP-1D" in t or ".pdf" in t]
    assert "Orders shipped (Earnings quality)" in shown
    assert "Held (Earnings quality)" in shown
    assert "Secured." in shown  # a reference-bearing cell keeps its own words
    assert "Audited count." in shown  # a cell without a reference is as written

    rows = iter(book["Sources"].values)
    header = next(rows)
    sources = [dict(zip(header, row, strict=True)) for row in rows]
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
