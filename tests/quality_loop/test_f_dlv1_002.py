"""F-DLV1-002 / T-DLV1-002-S04 (D-DLV1-001): the Model sheet draws no module code or source
reference.

SYNTHETIC: the run is the invented "Northbridge" case of `tests/credit_snapshot_case.py`. Its CP-1
handoff is edited here: the first T4.9 Limitations cell and the Basis cell of an appended T4.10
register (the columns of `tests/test_credit_snapshot_workbook.py`'s T4.10 table) hold one sentence.
The same sentence is the rationale of one reference driver in a hand-written bound model JSON, the
shape of that file's `test_synthetic_pinned_model_json_is_copied_as_history_and_forecast_values`.
The expected texts are literals; the scan is of the saved workbook re-opened with openpyxl.
"""

from __future__ import annotations

import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import credit_snapshot_case as cs
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

SENTENCE = "Per CP-1D; see NBG_annual_2025.pdf, page 82."
LIMITATION = "| 4.64 | Calculated | 1 | Rounded to two decimals. |"
KPIS = (
    "\n### T4.10 Operating KPIs\n\n"
    "| KPI | FY2025 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |\n"
    f"| Orders shipped | 240 | units | {SENTENCE} | NBG_annual_2025.pdf, page 40 |\n"
)


def _snapshot(tmp_path: Path) -> snap.Snapshot:
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    assert LIMITATION in text
    edited = text.replace(LIMITATION, f"| 4.64 | Calculated | 1 | {SENTENCE} |", 1) + KPIS
    handoff = tmp_path / "CP-1.md"
    handoff.write_text(edited, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": handoff})
    built = cs.build_case(tmp_path / "workspace", case)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))

    forecast = json.dumps(
        {
            "schema_version": "cpos-forecast-exact/1",
            "consumed": {"CP-1.md": snapshot.handoff_sha256["CP-1"]},
            "units": "GBP millions",
            "scale": "1000000",
            "outputs": {"REFERENCE": {"years": [{"year": 2026}, {"year": 2027}, {"year": 2028}]}},
            "reference_drivers": {
                "revenue_growth": {
                    "values": ["0.05", "0.04", "0.03"],
                    "category": "contractual",
                    "rationale": SENTENCE,
                    "limitation": None,
                }
            },
        }
    ).encode()
    calculation = json.dumps(
        {
            "schema_version": "cpos-model/1",
            "forecast_exact_file": "forecast_exact.json",
            "forecast_exact_sha256": cs.sha256(forecast),
        }
    ).encode()
    files = {"calculation.json": calculation, "forecast_exact.json": forecast}
    return replace(
        snapshot,
        model_files=files,
        source_sha256={
            **snapshot.source_sha256,
            **{f"model:{name}": cs.sha256(raw) for name, raw in files.items()},
        },
    )


def test_model_sheet_draws_no_source_reference(tmp_path: Path) -> None:
    book = load_workbook(BytesIO(writer.workbook_bytes(_snapshot(tmp_path))))
    rows = iter(book["Sources"].values)
    header = next(rows)
    sources = [dict(zip(header, row, strict=True)) for row in rows]
    kept = {(r["Block"], r["Row"]) for r in sources if r["Handoff text"] == SENTENCE}
    # The three edited cells reached the workbook, and their exact sentence is on Sources.
    assert len(kept) >= 3, kept

    leaked = [
        (cell.coordinate, cell.value)
        for row in book["Model"].iter_rows()
        for cell in row
        if isinstance(cell.value, str)
        and ("CP-1D" in cell.value or "NBG_annual_2025.pdf" in cell.value)
    ]
    assert leaked == []
