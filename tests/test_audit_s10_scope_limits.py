"""S10.2: E-DL-03 (scope limits follow the reader rule), migrated off the workbook. The model
reader (`credit_snapshot_model_blocks._blocks`, which fed the workbook's Model sheet) draws the
History and Forecast scope-limit rows with module codes as module names and keeps the text
exactly as written. GAP, reported in the slice report: `build_payload`'s model projection
(`credit_snapshot_axis.project_snapshot_model`) keeps only period columns, so scope-limit text
reaches no payload field; the check is therefore at the reader and the payload is checked for
leaked module codes and the run id."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_model_blocks as blocks
from deploy_workflow import credit_snapshot_payload as payload_mod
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
    return shot, payload_mod.build_payload(shot)


def _limit_cells(book, label):
    shot, _ = book
    block = blocks._blocks(shot)[blocks.MODEL, blocks.ASSUMPTIONS]
    return [c for c in block.cells if c.column == label]


@pytest.mark.parametrize(
    ("label", "written"), [("History scope", WRITTEN_HISTORY), ("Forecast scope", WRITTEN_FORECAST)]
)
def test_scope_limit_cells_draw_module_names_and_sources_keeps_the_text(book, label, written):
    cells = _limit_cells(book, label)
    assert len(cells) == len(written)
    for cell, text in zip(cells, written, strict=True):
        assert "CP-" not in cell.text
        assert "Financial foundation" in cell.text
        assert cell.written == text  # the exact text stays where Sources reads it


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def test_no_drawn_payload_text_holds_a_module_code_or_the_run_id(book):
    _, payload = book
    run_id = cs.CASES["full"].run_id
    for name, tree in payload.items():
        if name == "sources":
            continue  # provenance keeps the text as written
        for text in _strings(tree):
            assert "CP-" not in text and run_id not in text, (name, text)


def test_the_history_sentence_keeps_its_meaning_with_the_module_name(book):
    assert WRITTEN_HISTORY[0] == cpos_periods.NOT_DATED  # the sentence the model writes today
    assert _limit_cells(book, "History scope")[0].text == (
        "Historical columns are built from the periods Financial foundation labels; Financial "
        "foundation dates no period table for them, so the last twelve months are not checked "
        "for a short or changed fiscal year."
    )
