"""Every Credit Snapshot debt amount whose unit the handoff writes is drawn with that unit.

SYNTHETIC: the invented "Northbridge" case with its T4.18 prose replaced, and an invented dated
(`period_id`) T4.18 layout and model output. Also the retained TransDigm CP-1 files (as of
2024-09-30). Scope: the saved workbook, re-opened with openpyxl, and the writer's model-output
cells. Expected values are read by hand from the handoff lines.
"""

from __future__ import annotations

import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

LIVE = Path(__file__).parent / "fixtures" / "live_2026_11_15"
OWN_CURRENCY = (
    "All money columns below are in the instrument's own currency unless the Reporting Currency "
    "Amount column says otherwise."
)
SNAPSHOT_DEBT = ("Snapshot", "Capital structure")
MODEL_DEBT = ("Model", "Debt instruments")
MONEY = (
    *("Carrying Value", "Principal", "Drawn", "Commitment"),
    *("Reporting Currency Amount", "Annual Amortisation"),
)
OTHER = ("FX Rate", "Coupon or Margin", "Spread (bps)", "Maturity")


def saved(gathered):
    book = load_workbook(BytesIO(writer.workbook_bytes(gathered)))
    values = iter(book["Sources"].values)
    heads = next(values)
    return book, [dict(zip(heads, row, strict=True)) for row in values]


def headings(book, rows, view, columns):
    """The heading text drawn for each of `columns` in `view` (sheet, block)."""
    return {
        row["Column"]: book[view[0]][row["Cell"]].value
        for row in rows
        if (row["Sheet"], row["Block"]) == view
        and str(row["Row"]).startswith("(header")
        and row["Column"] in columns
    }


def full_case(tmp_path, edit):
    case = cs.CASES["full"]
    files = dict(case.handoffs)
    text = files["CP-1"].read_text(encoding="utf-8")
    files["CP-1"] = tmp_path / "CP-1.md"
    files["CP-1"].write_text(edit(text), encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    return saved(snap.gather(snap.load_run(built.folder, built.stores.both())))


def direct(raw):
    run = snap.SnapshotRun(
        issuer="Northbridge Holdings plc",
        as_of="2026-03-31",
        pathway="credit_snapshot",
        run_id="synthetic-debt-units",
        handoffs={"CP-1": raw},
        context=None,
        references=(),
    )
    return saved(snap.gather(run))


def noted(note):
    def edit(text):
        assert text.split("\n")[45] == OWN_CURRENCY
        return text.replace(OWN_CURRENCY, note)

    return edit


def test_every_model_debt_money_heading_carries_the_declared_unit(tmp_path):
    book, rows = full_case(tmp_path, noted("All money columns below are GBP thousands."))
    assert headings(book, rows, MODEL_DEBT, (*MONEY, *OTHER)) == {
        **{column: f"{column} (GBP thousands)" for column in MONEY},
        **{column: column for column in OTHER},
    }


def test_a_money_column_that_writes_a_percentage_is_not_headed_with_money(tmp_path):
    def edit(text):
        text = noted("All money columns below are GBP thousands.")(text)
        assert "| 2031-03-31 | 6.0 |" in text
        return text.replace("| 2031-03-31 | 6.0 |", "| 2031-03-31 | 1.0% |")

    book, rows = full_case(tmp_path, edit)
    assert headings(book, rows, MODEL_DEBT, ("Annual Amortisation", "Commitment")) == {
        "Annual Amortisation": "Annual Amortisation",
        "Commitment": "Commitment (GBP thousands)",
    }


def test_a_stated_gap_that_mentions_a_percentage_does_not_remove_the_money_unit(tmp_path):
    def edit(text):
        text = noted("All money columns below are GBP thousands.")(text)
        gap = "| 2029-06-30 | Not supplied: none stated |"
        assert gap in text
        return text.replace(gap, "| 2029-06-30 | Not supplied: 1% step not stated |")

    book, rows = full_case(tmp_path, edit)
    assert headings(book, rows, MODEL_DEBT, ("Annual Amortisation",)) == {
        "Annual Amortisation": "Annual Amortisation (GBP thousands)"
    }


def test_the_retained_accepted_statement_heads_carrying_value_and_commitment(tmp_path):
    raw = (LIVE / "earnings_update-CP-1-draft3-accepted.md").read_bytes()
    book, rows = direct(raw)  # line 219: "All money columns below are USD millions at the ..."
    assert headings(book, rows, MODEL_DEBT, ("Carrying Value", "Commitment", "Currency")) == {
        "Carrying Value": "Carrying Value (USD millions)",
        "Commitment": "Commitment (USD millions)",
        "Currency": "Currency",
    }


def test_the_retained_monetary_entries_declaration_heads_both_views(tmp_path):
    raw = (LIVE / "distressed-CP-1-draft1.md").read_bytes()
    book, rows = direct(raw)  # "All monetary entries in this table are US$m. Fixed-rate ..."
    model = ("Carrying Value", "Principal", "Drawn", "Commitment", "Annual Amortisation")
    assert headings(book, rows, MODEL_DEBT, model) == {c: f"{c} (US$m)" for c in model}
    assert headings(book, rows, SNAPSHOT_DEBT, ("Principal", "Drawn")) == {
        c: f"{c} (US$m)" for c in ("Principal", "Drawn")
    }
    percent = [r for r in rows if r["Column"] == "% EV" and r["Kind"] == "formula"]
    assert percent  # the wider wording heads columns only: % EV still reads no principal scale
    assert {book["Snapshot"][r["Cell"]].value for r in percent} == {'=""'}


@pytest.mark.parametrize(
    "later",
    [
        "Commitments are in EUR thousands.",
        "Commitment is an exception.",
        "Undrawn lines are shown in millions.",
    ],
)
def test_a_declaration_followed_by_a_further_unit_statement_heads_nothing(tmp_path, later):
    book, rows = full_case(tmp_path, noted(f"All monetary entries in this table are US$m. {later}"))
    assert headings(book, rows, MODEL_DEBT, MONEY) == {column: column for column in MONEY}


DATED = """# Northbridge Holdings plc
## Findings
### T4.14 Model Period Register

| period_id | fiscal_year | period_type | start_date | end_date | currency | unit |
| --- | --- | --- | --- | --- | --- | --- |
| year_a | 2024 | FY | 2024-01-01 | 2024-12-31 | USD | {unit} |
| year_b | 2025 | FY | 2025-01-01 | 2025-12-31 | USD | {unit} |

### T4.18 Debt Facility Register
{note}
| facility_id | facility_name | period_id | principal | commitment | currency | margin_or_coupon |
| --- | --- | --- | --- | --- | --- | --- |
| fac_a | Revolver | year_a | 120 | 150 | USD | 200 bps |
| fac_a | Revolver | year_b | 100 | 150 | {currency} | 250 bps |
"""
DATED_COLUMNS = (
    *("FY2024", "FY2025", "FY2024 / commitment", "FY2025 / commitment"),
    *("FY2024 / currency", "FY2024 / margin or coupon"),
)


def dated_headings(unit="millions", note="", currency="USD"):
    book, rows = direct(DATED.format(unit=unit, note=note, currency=currency).encode())
    return headings(book, rows, MODEL_DEBT, DATED_COLUMNS)


def expected_dated(first, second):
    def headed(column, unit):
        return column if unit is None else f"{column} ({unit})"

    return {
        "FY2024": headed("FY2024", first),
        "FY2025": headed("FY2025", second),
        "FY2024 / commitment": headed("FY2024 / commitment", first),
        "FY2025 / commitment": headed("FY2025 / commitment", second),
        "FY2024 / currency": "FY2024 / currency",
        "FY2024 / margin or coupon": "FY2024 / margin or coupon",
    }


@pytest.mark.parametrize(
    ("given", "first", "second"),
    [
        ({}, "USD millions", "USD millions"),
        ({"unit": "thousands"}, "USD thousands", "USD thousands"),
        ({"note": "\nAll money columns below are USD millions.\n"}, "USD millions", "USD millions"),
        ({"unit": "", "note": "\nAll money columns below are USD bn.\n"}, "USD bn", "USD bn"),
        ({"unit": ""}, None, None),
        # the 2025 row states EUR against a USD period: no unit is attributed to that period
        ({"currency": "EUR"}, "USD millions", None),
        # the debt note and the period register write different scales: neither is chosen
        ({"note": "\nAll money columns below are USD thousands.\n"}, None, None),
    ],
)
def test_dated_debt_amounts_are_headed_with_the_written_unit_of_their_period(given, first, second):
    assert dated_headings(**given) == expected_dated(first, second)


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
