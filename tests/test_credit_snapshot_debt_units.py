"""A Model row never shows one model output figure under another's unit.

SYNTHETIC: the invented "Northbridge" case with an invented retained model output. Expected cells
are read by hand from the entries below.
"""

from __future__ import annotations

import json
from dataclasses import replace

import credit_snapshot_case as cs

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer


def with_retained_model(built, gathered, values):
    """`gathered` with a retained model output holding `values` (period -> key -> entry)."""
    annual = built.handoff_text["CP-1"].encode()
    current = b"SYNTHETIC CP-2 current synthesis\n"
    calculation = {
        "schema_version": "retained-handoff-model/1",
        "annual_periods": list(values),
        "inputs": {
            "annual": {"path": "annual.md", "sha256": cs.sha256(annual)},
            "current_synthesis": {"path": "current_synthesis.md", "sha256": cs.sha256(current)},
        },
        "values": values,
    }
    files = {
        "calculation.json": json.dumps(calculation).encode(),
        "annual.md": annual,
        "current_synthesis.md": current,
    }
    return replace(
        gathered,
        handoff_sha256={**gathered.handoff_sha256, "CP-2": cs.sha256(current)},
        model_files=files,
        source_sha256={
            **gathered.source_sha256,
            **{f"model:{name}": cs.sha256(raw) for name, raw in files.items()},
        },
    )


def test_model_outputs_in_different_units_never_share_a_model_row(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    gathered = snap.gather(snap.load_run(built.folder, built.stores.both()))
    thousands = {"amount": "4500", "unit": "THOUSANDS", "currency": "USD", "scale": "1000"}
    millions = {"amount": "5", "unit": "MILLIONS", "currency": "USD", "scale": "1000000"}
    values = {
        "FY2023": {"opening_debt": thousands},
        "FY2024": {"opening_debt": millions},
        "FY2025": {"opening_debt": thousands},
    }
    cells = writer._model_output_cells(with_retained_model(built, gathered, values))
    assert {(c.row, c.column, c.text) for c in cells if c.row.startswith("Opening debt")} == {
        ("Opening debt", "FY2023", "4500"),
        ("Opening debt", "FY2025", "4500"),
        ("Opening debt", "Unit", "USD thousands"),
        ("Opening debt (USD millions)", "FY2024", "5"),
        ("Opening debt (USD millions)", "Unit", "USD millions"),
    }
