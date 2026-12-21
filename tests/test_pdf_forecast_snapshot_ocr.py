"""Independent answer keys for the PDF pathway forecast, snapshot and citation fixes."""

from __future__ import annotations

import hashlib
import json
import logging
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from deploy_workflow import credit_snapshot, method_scripts_completeness
from deploy_workflow.owners import cp2g, cpos_forecast, cpos_launch, cpos_launch_prompts
from tests.test_cpos_launch import BASE, _cp1_doc, _operand, layer1_block, legacy_forecast_block

TAX = "tax_wc_pct_revenue"
UNSIGNED = ("ebitda_margin", "capex_pct_revenue", "interest_rate")
DRIVER_VALUES = {
    "revenue_growth": "0",
    "ebitda_margin": "0.20",
    "capex_pct_revenue": "0.05",
    TAX: "-0.0200",
    "interest_rate": "0.05",
    "dividends": "0",
    "debt_repayment": "0",
}
PDF = "Annual Report 2025.pdf"
REGISTER = "T2D.1"
HEADING = "#### T2D.1 Source Register"
TAG = "<!-- table-id: T2D.1 -->"
TABLE = "| Col1 | Col2 |\n|---|---|\n| A | B |\n"


def _driver(values: list[str | None]) -> dict[str, object]:
    return {
        "values": values,
        "category": "Analyst Interpretation",
        "rationale": "Run-rate assumption.",
        "limitation": None,
    }


@pytest.mark.parametrize(
    ("name", "values", "allowed"),
    [
        (TAX, ["-0.0200", "-0.0150", "0.0000"], True),
        (TAX, ["-1", "-1.0000", "1.0000"], True),
        (TAX, ["0", "-1.0001", "0"], False),
        (TAX, ["0", "0", "1.0001"], False),
        *((name, ["-0.01", "0", "0"], False) for name in UNSIGNED),
    ],
)
def test_forecast_fraction_drivers_respect_their_own_signed_bounds(
    name: str, values: list[str], allowed: bool
) -> None:
    base = {key: _driver(["0"] * 3) for key in DRIVER_VALUES}
    base[name] = _driver(list(values))
    models = ((cp2g.BaseDrivers, base), (cpos_forecast.CaseDrivers, {name: base[name]}))
    for model, payload in models:
        wire = json.dumps(payload)
        if allowed:
            assert getattr(model.model_validate_json(wire), name).values == tuple(values)
        else:
            with pytest.raises(ValidationError, match=name):
                model.model_validate_json(wire)


@pytest.mark.parametrize(("name", "minimum"), [(TAX, "-1"), *((name, "0") for name in UNSIGNED)])
def test_driver_input_bounds_match_the_forecast_schema(name: str, minimum: str) -> None:
    driver = cp2g.BaseDrivers.model_fields[name].annotation
    assert cp2g._BOUNDS[driver] == {"min": minimum, "max": "1", "places": 4}


def test_signed_tax_wc_inflow_increases_exact_forecast_cash_flow() -> None:
    payload = {name: _driver([value] * 3) for name, value in DRIVER_VALUES.items()}
    base = cp2g.BaseDrivers.model_validate_json(json.dumps(payload))
    opening = dict.fromkeys(BASE, "0") | dict(revenue="1000", debt="400", cash="100", undrawn="50")
    operands = cp2g.Operands(**{name: cp2g.Val(Decimal(value)) for name, value in opening.items()})
    drivers = cp2g.Drivers.from_submission(base)
    first = cp2g.forecast(operands=operands, drivers=drivers, shock=None).years[0]
    assert (first.tax_wc.amount, first.cfo.amount, first.fcf.amount) == (
        Decimal("-20"),
        Decimal("200"),
        Decimal("150"),
    )


def _layer1_issues(block: str, *, fresh: bool = True) -> tuple[str, ...]:
    instructions = cpos_launch_prompts.LAYER1_FORECAST_BLOCK.encode() if fresh else b"Legacy."
    task = SimpleNamespace(
        module_id="CP-1", instructions=instructions, handoffs={}, prior_issues=None
    )
    handoff = _cp1_doc("", head="Figures in USD millions.\n\n").replace("__BLOCK__", block)
    return cpos_launch._forecast_issues(task, handoff)


@pytest.mark.parametrize(
    "block",
    [
        "",
        layer1_block(scale=1, currency="USD", years=[]),
        layer1_block(
            scale=1,
            currency="USD",
            base={
                name: _operand("1234" if name == "revenue" else value, name)
                for name, value in BASE.items()
            },
        ),
        layer1_block(),
        layer1_block(scale=1),
        legacy_forecast_block(scale=1, currency="USD"),  # states a downside shock
        layer1_block(scale=1, currency="USD", upside_drivers={"interest_rate": _driver(["0"] * 3)}),
    ],
    ids=["no-heading", "years", "wrong-cell", "no-unit", "no-currency", "shock", "case"],
)
def test_fresh_layer1_refuses_malformed_forecast_inputs(block: str) -> None:
    issues = _layer1_issues(block)
    assert any(issue.startswith("Forecast inputs:") for issue in issues), issues
    assert _layer1_issues(block, fresh=False) == ()


def test_fresh_layer1_accepts_valid_signed_forecast_inputs() -> None:
    drivers = {name: _driver([value] * 3) for name, value in DRIVER_VALUES.items()}
    assert _layer1_issues(layer1_block(scale=1, currency="USD", base_drivers=drivers)) == ()


@pytest.mark.parametrize(
    ("values", "limits", "allowed"),
    [
        ([None, None, None], ["No supported run-rate anchors."], True),
        (None, ["No supported run-rate anchors."], False),
        (["0.05", None, None], ["No supported run-rate anchors."], False),
        ([None, None], ["No supported run-rate anchors."], False),
        ([None, None, None], [], False),
    ],
    ids=["complete", "missing-driver", "partial-null", "short-vector", "no-limits"],
)
def test_fresh_layer1_decline_requires_seven_complete_vectors_and_a_reason(
    values: list[str | None] | None, limits: list[str], allowed: bool
) -> None:
    drivers = {name: _driver([None] * 3) for name in DRIVER_VALUES if name != TAX}
    if values is not None:
        drivers[TAX] = _driver(values)
    block = layer1_block(scale=1, currency="USD", base_drivers=drivers, scope_limits=limits)
    if allowed:
        assert _layer1_issues(block) == ()
    else:
        issues = _layer1_issues(block)
        assert any(issue.startswith("Forecast inputs:") for issue in issues), issues


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("annual0.pdf", b"%PDF-1.7\n\xff\xfe"),
        ("annual1.pdf", b"%PDF-1.7\n\x81"),
        ("presentation", b"%PDF-1.7\n\x00"),
        *((name, b"\x81") for name in ("notes.md", "filing.html", "letter.docx", "metadata.json")),
        ("rv.xlsx", b"PK\x03\x04corrupt workbook"),
    ],
)
def test_market_lookup_warns_for_an_unreadable_workbook_and_skips_documents(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, raw: bytes
) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    digest = hashlib.sha256(raw).hexdigest()
    (inputs / digest).write_bytes(raw)
    with caplog.at_level(logging.WARNING, logger=credit_snapshot.__name__):
        assert credit_snapshot._market_sheets(
            tmp_path, {name: {"path": name, "sha256": digest}}
        ) == ()
    warnings = [
        record.message for record in caplog.records if record.name == credit_snapshot.__name__
    ]
    if name == "rv.xlsx":
        (warning,) = warnings
        assert warning.startswith("credit snapshot: source rv.xlsx is skipped:")
        assert "it cannot be read as a sheet:" in warning
    else:
        assert warnings == []


@pytest.mark.parametrize("starts", [(HEADING, TAG), (TAG, HEADING)])
def test_snapshot_reads_adjacent_heading_and_tag_as_one_register(starts: tuple[str, str]) -> None:
    text = "\n".join((*starts, TABLE))
    table = credit_snapshot._doc("CP-2D", text.encode()).register(REGISTER)
    assert table.headers == ("Col1", "Col2")
    assert [row.cells for row in table.rows] == [("A", "B")]


def test_genuine_duplicate_snapshot_register_is_refused() -> None:
    text = f"{HEADING}\n{TABLE}\n{TAG}\n{TABLE}"
    message = "the handoff has 2 T2D.1 registers"
    with pytest.raises(credit_snapshot._Unreadable, match=message):
        credit_snapshot._doc("CP-2D", text.encode()).register(REGISTER)
    assert method_scripts_completeness.tables(text, REGISTER) == message


def test_completeness_keeps_both_subtables_under_a_paired_register() -> None:
    text = f"### T2D.1 Overview\n{TAG}\n#### First\n{TABLE}\n#### Second\n{TABLE.replace('A', 'C')}"
    assert method_scripts_completeness.tables(text, REGISTER) == [
        (["Col1", "Col2"], [["A", "B"]]),
        (["Col1", "Col2"], [["C", "B"]]),
    ]


@pytest.mark.parametrize(
    ("line", "flagged"),
    [
        (f"| Quality | Cover image ({PDF}, page 2; read by OCR) noted |", ()),
        (f"| Notes | Cover ({PDF}, page 2; read by OCR) and {PDF}, page 3 |", (3,)),
        (f"| Notes | {PDF}, page 2 and (other.pdf, page 1; read by OCR) |", (2,)),
        (f"| Notes | Cover ({PDF}, page 2; read by OCR |", (2,)),
        (f"| Net debt | 4,003.0 | {PDF}, page 2 | other.pdf, page 1; read by OCR |", (2,)),
        (f"Basis: {PDF}, page 2 (read by OCR).", (2,)),
        (f"Basis: {PDF}, page 2 (not read by OCR).", (2,)),
        (f"Basis: {PDF}, page 2, read by OCR.", (2,)),
        (f"Basis: {PDF}, page 2 | read by OCR.", (2,)),
    ],
)
def test_ocr_marker_is_scoped_to_its_parenthetical_citation(
    monkeypatch: pytest.MonkeyPatch, line: str, flagged: tuple[int, ...]
) -> None:
    monkeypatch.setattr(cpos_launch, "_ocr_pages", lambda task: {PDF: frozenset({2, 3})})
    task = SimpleNamespace(prior_issues=None, sources={PDF: b"", "other.pdf": b""})
    issues = cpos_launch._ocr_citation_issues(task, line)
    assert len(issues) == len(flagged)
    for issue, page in zip(issues, flagged, strict=True):
        assert issue.startswith(f"`{PDF}` page {page} was read by OCR,")
