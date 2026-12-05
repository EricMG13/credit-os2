"""S10.2: E-DL-03 (scope limits follow the reader rule). The Model sheet's History and Forecast
scope-limit rows draw module codes as module names; Sources keeps the text exactly as written."""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import replace

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow.owners import cpos_periods

WRITTEN_HISTORY = [
    (
        "Historical columns are built from the periods CP-1 labels; CP-1 dates no period table "
        "for them, so the last twelve months are not checked for a short or changed fiscal year."
    ),
    "CP-1 column headers not read as periods: September 30, 2025.",
]
WRITTEN_FORECAST = ["CP-2G prints no downside driver, so CP-1 figures are shown unchanged."]


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    built = cs.build_case(tmp_path_factory.mktemp("limits"), cs.CASES["full"])
    shot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    forecast = {
        "schema_version": "cpos-forecast-exact/1",
        "consumed": {"CP-1.md": shot.handoff_sha256["CP-1"]},
        "units": "GBP millions",
        "scale": "1000000",
        "outputs": {
            "REFERENCE": {"years": [{"year": 2026, "revenue": {"amount": "1300", "reason": None}}]}
        },
        "reference_drivers": {
            "revenue_growth": {
                "values": ["0.05"],
                "category": "contractual",
                "rationale": "Synthetic driver",
                "limitation": None,
            }
        },
        "scope_limits": WRITTEN_FORECAST,
    }
    forecast_bytes = json.dumps(forecast).encode()
    calculation = {
        "schema_version": "cpos-model/1",
        "forecast_exact_file": "forecast_exact.json",
        "forecast_exact_sha256": hashlib.sha256(forecast_bytes).hexdigest(),
        "history": {"schema_version": "cpos-history/1", "columns": [], "limits": WRITTEN_HISTORY},
    }
    files = {
        "calculation.json": json.dumps(calculation).encode(),
        "forecast_exact.json": forecast_bytes,
    }
    shot = replace(
        shot,
        model_files=files,
        source_sha256={
            **shot.source_sha256,
            **{f"model:{name}": cs.sha256(raw) for name, raw in files.items()},
        },
    )
    return load_workbook(io.BytesIO(writer.workbook_bytes(shot)))


def _limit_rows(book, label):
    sheet = book["Sources"]
    header = [c.value for c in sheet[1]]
    rows = [
        dict(zip(header, (c.value for c in r), strict=True)) for r in sheet.iter_rows(min_row=2)
    ]
    return [
        r for r in rows if r["Sheet"] == "Model" and r["Column"] == label and r["Kind"] != "label"
    ]


@pytest.mark.parametrize(
    ("label", "written"), [("History scope", WRITTEN_HISTORY), ("Forecast scope", WRITTEN_FORECAST)]
)
def test_scope_limit_cells_draw_module_names_and_sources_keeps_the_text(book, label, written):
    rows = _limit_rows(book, label)
    assert len(rows) == len(written)
    for row, text in zip(rows, written, strict=True):
        shown = book["Model"][row["Cell"]].value
        assert "CP-" not in shown
        assert "Financial foundation" in shown
        assert row["Cell"] and text in {
            r["Handoff text"]
            for r in _source_rows(book)
            if r["Row"] == row["Row"] and r["Column"] == "As written"
        }


def _source_rows(book):
    sheet = book["Sources"]
    header = [c.value for c in sheet[1]]
    return [
        dict(zip(header, (c.value for c in r), strict=True)) for r in sheet.iter_rows(min_row=2)
    ]


def test_no_model_cell_holds_a_module_code_or_the_run_id(book):
    run_id = cs.CASES["full"].run_id
    for sheet in ("Snapshot", "Model", "Inputs", "Matrix"):
        for row in book[sheet].iter_rows():
            for c in row:
                if isinstance(c.value, str) and not c.value.startswith("="):
                    assert "CP-" not in c.value and run_id not in c.value, (sheet, c.coordinate)


def test_the_history_sentence_keeps_its_meaning_with_the_module_name(book):
    assert WRITTEN_HISTORY[0] == cpos_periods.NOT_DATED  # the sentence the model writes today
    first = _limit_rows(book, "History scope")[0]
    assert book["Model"][first["Cell"]].value == (
        "Historical columns are built from the periods Financial foundation labels; Financial "
        "foundation dates no period table for them, so the last twelve months are not checked "
        "for a short or changed fiscal year."
    )
