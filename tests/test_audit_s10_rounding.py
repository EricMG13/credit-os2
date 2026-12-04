"""S10.3: E-DL-04. A computed figure beyond 15 significant digits is a number rounded half-even to
15 significant digits; Sources keeps the exact text. A copied figure beyond 15 digits stays text.
Expected values are written by hand in this file from the inputs, never from the delivery code."""

from __future__ import annotations

import io
import json
from dataclasses import replace

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

# (exact text written by the model, the hand-rounded 15 significant digits)
HISTORY = {
    "total_leverage": ("8.333333333333333333333333333333333333", 8.33333333333333),
    "net_leverage": ("0.1234567890123455", 0.123456789012346),  # a tie, the 15th digit odd: up
    "coverage": ("0.1234567890123445", 0.123456789012344),  # a tie, the 15th digit even: stays
    "closing_debt": ("487.5", 487.5),  # a number today: unchanged
}
FORMATS = {  # the Financials block adds the bracketed negative form
    "total_leverage": f"0.{'0' * 14};(0.{'0' * 14})",
    "net_leverage": f"0.{'0' * 15};(0.{'0' * 15})",
    "coverage": f"0.{'0' * 15};(0.{'0' * 15})",
    "closing_debt": "0.0;(0.0)",
}
PERCENT = ("0.08333333333333333333333333333333333333", 0.0833333333333333)


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    built = cs.build_case(tmp_path_factory.mktemp("rounding"), cs.CASES["full"])
    shot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    values = {k: {"amount": text, "reason": None} for k, (text, _) in HISTORY.items()}
    values["fcf_to_debt"] = {"amount": PERCENT[0], "reason": None}
    exact = json.dumps(
        {
            "schema_version": "cpos-forecast-exact/1",
            "consumed": {"CP-1.md": shot.handoff_sha256["CP-1"]},
            "scale": 1000,
            "units": "USD millions",
            "outputs": {},
        }
    ).encode()
    calculation = {
        "schema_version": "cpos-model/1",
        "forecast_exact_file": "forecast_exact.json",
        "forecast_exact_sha256": cs.sha256(exact),
        "history": {
            "schema_version": "cpos-history/1",
            "columns": [
                {
                    "id": "FY2025",
                    "label": "FY2025",
                    "kind": "FY",
                    "reason": None,
                    "start": "2025-01-01",
                    "end": "2025-12-31",
                    "values": values,
                }
            ],
        },
    }
    files = {"forecast_exact.json": exact, "calculation.json": json.dumps(calculation).encode()}
    shot = replace(
        shot,
        model_files=files,
        source_sha256=shot.source_sha256 | {f"model:{n}": cs.sha256(r) for n, r in files.items()},
    )
    return load_workbook(io.BytesIO(writer.workbook_bytes(shot)))


def _rows(book):
    sheet = book["Sources"]
    header = [c.value for c in sheet[1]]
    return [
        dict(zip(header, (c.value for c in r), strict=True)) for r in sheet.iter_rows(min_row=2)
    ]


def _at(book, text):
    (row,) = [
        r
        for r in _rows(book)
        if r["Sheet"] == "Model"
        and r["Section"] == "calculation.json"
        and r["Handoff text"] == text
    ]
    return row, book["Model"][row["Cell"]]


@pytest.mark.parametrize("key", ["total_leverage", "net_leverage", "coverage", "closing_debt"])
def test_a_computed_ratio_is_a_number_of_15_significant_digits(case, key):
    text, wanted = HISTORY[key]
    row, cell = _at(case, text)
    assert cell.data_type == "n"
    assert cell.value == wanted
    assert cell.alignment.horizontal == "right"
    assert cell.number_format == FORMATS[key]  # shows the 15 digits written to it
    assert row["Handoff text"] == text  # Sources keeps the exact text


@pytest.mark.parametrize("key", ["total_leverage", "net_leverage", "coverage"])
def test_a_rounded_cell_is_kind_computed_on_sources(case, key):
    row, _ = _at(case, HISTORY[key][0])
    assert row["Kind"] == "computed"


def test_a_rounded_percentage_keeps_the_percentage_format(case):
    row, cell = _at(case, PERCENT[0])
    assert (cell.data_type, cell.value, cell.number_format) == ("n", PERCENT[1], "0.00%")
    assert row["Kind"] == "computed"


def test_a_copied_figure_beyond_15_digits_stays_exact_text(case):
    (row,) = [
        r
        for r in _rows(case)
        if r["Sheet"] == "Model" and r["Handoff text"] == "298.12345678901234567"
    ]
    cell = case["Model"][row["Cell"]]
    assert (cell.data_type, cell.value, row["Kind"]) == ("s", "298.12345678901234567", "copied")
