"""Every Credit Snapshot debt amount whose unit the handoff writes is drawn with that unit.

SYNTHETIC: the invented "Northbridge" case with its T4.18 prose replaced, and an invented dated
(`period_id`) T4.18 layout and model output. Also the retained TransDigm CP-1 files (as of
2024-09-30). Scope: the interactive report's payload (`capitalStructure.unit`, the model rows) and
the T4.18 unit readers. Expected values are read by hand from the handoff lines.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod

LIVE = Path(__file__).parent / "fixtures" / "live_2026_11_15"
OWN_CURRENCY = (
    "All money columns below are in the instrument's own currency unless the Reporting Currency "
    "Amount column says otherwise."
)


def capital_unit(gathered):
    """The unit the interactive report heads the capital structure's outstanding amounts with."""
    return payload_mod.build_payload(gathered)["capitalStructure"]["unit"]


def full_case(tmp_path, edit):
    case = cs.CASES["full"]
    files = dict(case.handoffs)
    text = files["CP-1"].read_text(encoding="utf-8")
    files["CP-1"] = tmp_path / "CP-1.md"
    files["CP-1"].write_text(edit(text), encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    return snap.gather(snap.load_run(built.folder, built.stores.both()))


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
    return snap.gather(run)


def noted(note):
    def edit(text):
        assert text.split("\n")[45] == OWN_CURRENCY
        return text.replace(OWN_CURRENCY, note)

    return edit


def one_currency(note, currency):
    """The note in place, and all five invented T4.18 instruments stating `currency`."""

    def edit(text):
        text = noted(note)(text)
        rows = r"(\| (?:Senior secured|Senior unsecured|Secured) \| )(?:USD|EUR|GBP)( \|)"
        text, changed = re.subn(rows, rf"\g<1>{currency}\g<2>", text)
        assert changed == 5
        return text

    return edit


def test_every_debt_money_heading_carries_the_declared_unit_of_one_currency_rows(tmp_path):
    gathered = full_case(
        tmp_path, one_currency("All money columns below are GBP thousands.", "GBP")
    )
    assert capital_unit(gathered) == "GBP thousands"


@pytest.mark.parametrize(
    "note",
    ["All money columns below are GBP thousands.", "All monetary entries in this table are GBP m."],
)
def test_a_column_holding_another_currency_row_names_no_unit(tmp_path, note):
    # Term Loan B is USD and the 2032 notes EUR, so the outstanding column names no unit.
    assert capital_unit(full_case(tmp_path, noted(note))) is None


def test_the_reporting_currency_amount_is_not_headed_with_another_currency(tmp_path):
    # every instrument is USD, the statements are GBP: the capital structure takes the USD unit
    gathered = full_case(tmp_path, one_currency("All money columns below are USD millions.", "USD"))
    assert capital_unit(gathered) == "USD millions"


@pytest.mark.parametrize("currency", ["EUR", "USD / EUR"])
def test_one_other_currency_row_in_the_retained_table_removes_the_heading_unit(currency):
    raw = (LIVE / "distressed-CP-1-draft1.md").read_text(encoding="utf-8")
    row = "| Secured | Senior, equal payment rank with senior debt | USD |"
    line = next(x for x in raw.split("\n") if x.startswith("| 2033 secured notes |"))
    assert row in line
    gathered = direct(raw.replace(line, line.replace(row, row.replace("USD", currency))).encode())
    assert capital_unit(gathered) is None


def test_the_retained_accepted_statement_heads_carrying_value_and_commitment():
    raw = (LIVE / "earnings_update-CP-1-draft3-accepted.md").read_bytes()
    # line 219: "All money columns below are USD millions at the ..."
    assert payload_mod.debt_heading_unit(snap._doc("CP-1", raw)) == "USD millions"


def test_the_retained_monetary_entries_declaration_heads_the_capital_structure():
    raw = (LIVE / "distressed-CP-1-draft1.md").read_bytes()
    # "All monetary entries in this table are US$m. Fixed-rate ..."
    assert capital_unit(direct(raw)) == "US$m"
    # the wider wording heads columns only: % EV still reads no principal scale
    assert payload_mod.principal_unit(snap._doc("CP-1", raw)) is None


@pytest.mark.parametrize(
    "later",
    [
        "Commitments are in EUR thousands.",
        "Commitment is an exception.",
        "Undrawn lines are shown in millions.",
        "The Japanese term loan is shown in yen.",
        "The Swiss bond is stated in Swiss francs.",
        "Commitments are stated in mn.",
        "Commitment for the ABL is in '000.",
        "Annual amortisation is given in basis points of original principal.",
        "Drawn amounts are at their original issue denomination.",
    ],
)
def test_a_declaration_followed_by_a_further_unit_statement_heads_nothing(tmp_path, later):
    note = f"All monetary entries in this table are US$m. {later}"
    assert capital_unit(full_case(tmp_path, one_currency(note, "USD"))) is None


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
    model = payload_mod.build_payload(with_retained_model(built, gathered, values))["model"]
    opening = [
        row
        for section in model["sections"]
        for row in section["rows"]
        if row["label"].startswith("Opening debt")
    ]
    # the retained FY2024 period is drawn with its end date: `FY2024 / 2024-12-31`
    assert {
        (row["label"], period, cell["value"], row["unit"])
        for row in opening
        for period, cell in row["cells"].items()
        if cell["value"] is not None
    } == {
        ("Opening debt", "FY2023", "4500", "USD thousands"),
        ("Opening debt", "FY2025 / 2025-12-31", "4500", "USD thousands"),
        ("Opening debt (USD millions)", "FY2024 / 2024-12-31", "5", "USD millions"),
    }


@pytest.mark.parametrize(
    "bad_currency",
    [
        "Not supplied: currency not stated",
        "Multiple",
        "$",
        "Not supplied: not GBP",
        "Not stated: GBP",
        "Not GBP",
        "GBP?",
        "N/A (GBP)",
        "N/A: GBP",
        "n.a. (GBP)",
        "None (GBP)",
        "GBP (TBC)",
        "GBP / $",
        "Assumed GBP",
        "GBP (estimated)",
        "GBP (unverified)",
    ],
)
def test_non_blank_gap_ambiguous_or_negated_currency_withholds_heading_unit(tmp_path, bad_currency):
    def edit(text):
        text = one_currency("All money columns below are GBP thousands.", "GBP")(text)
        row = "| First lien | Senior secured | GBP |"
        assert row in text
        return text.replace(row, f"| First lien | Senior secured | {bad_currency} |", 1)

    assert capital_unit(full_case(tmp_path, edit)) is None


def test_aus_dollar_is_not_treated_as_usd(tmp_path):
    def edit(text):
        text = one_currency("All money columns below are USD millions.", "USD")(text)
        row = "| First lien | Senior secured | USD |"
        assert row in text
        return text.replace(row, "| First lien | Senior secured | AUS$ |", 1)

    assert capital_unit(full_case(tmp_path, edit)) is None


@pytest.mark.parametrize(
    "good_currency",
    [
        "**GBP**",
        "`GBP`",
        "_GBP_",
        "£",
        "British pounds",
        "GBP (millions)",
        "GBP reporting currency",
        "GBP reporting equivalent",
    ],
)
def test_explicit_allowlisted_currency_formats_keep_heading_unit(tmp_path, good_currency):
    def edit(text):
        text = one_currency("All money columns below are GBP thousands.", "GBP")(text)
        row = "| First lien | Senior secured | GBP |"
        assert row in text
        return text.replace(row, f"| First lien | Senior secured | {good_currency} |", 1)

    assert capital_unit(full_case(tmp_path, edit)) == "GBP thousands"


def test_blank_currency_cell_still_uses_declared_heading_unit(tmp_path):
    def edit(text):
        text = one_currency("All money columns below are GBP thousands.", "GBP")(text)
        row = "| First lien | Senior secured | GBP |"
        assert row in text
        return text.replace(row, "| First lien | Senior secured |  |", 1)

    assert capital_unit(full_case(tmp_path, edit)) == "GBP thousands"


# --- Fix round 1 of R1: the heading unit is withheld for rows that are not plain money -----------

GBP_THOUSANDS = "All money columns below are GBP thousands."
TERM_LOAN_FIGURES = "| 588.0 | 600.0 | 600.0 |"


@pytest.mark.parametrize("figure", ["100%", "350 bps", "**1.0%**", "100 basis points"])
@pytest.mark.parametrize("column", ["principal", "drawn"])
def test_r1_a_percentage_or_spread_in_principal_or_drawn_withholds_the_unit(
    tmp_path, figure, column
):
    one, two = (figure, "600.0") if column == "principal" else ("600.0", figure)

    def edit(text):
        text = one_currency(GBP_THOUSANDS, "GBP")(text)
        assert TERM_LOAN_FIGURES in text
        return text.replace(TERM_LOAN_FIGURES, f"| 588.0 | {one} | {two} |", 1)

    assert capital_unit(full_case(tmp_path, edit)) is None


def test_r1_two_currency_columns_withhold_the_unit(tmp_path):
    def edit(text):
        text = one_currency(GBP_THOUSANDS, "GBP")(text)
        head, tail = text.split("### T4.18 Debt instruments\n", 1)
        table, rest = tail.split("### T4.9", 1)
        lines = [
            line
            + (
                " Currency |"
                if "Instrument |" in line
                else " --- |"
                if "---|" in line
                else " GBP |"
            )
            if line.startswith("|")
            else line
            for line in table.split("\n")
        ]
        return head + "### T4.18 Debt instruments\n" + "\n".join(lines) + "### T4.9" + rest

    assert capital_unit(full_case(tmp_path, edit)) is None


def dated_edit(registered_unit, currency="GBP"):
    """The T4.18 declaring GBP thousands, with a period_id column and a T4.14 registering
    `currency` and `registered_unit` for that period."""

    def edit(text):
        text = one_currency(GBP_THOUSANDS, "GBP")(text)
        head, tail = text.split("### T4.18 Debt instruments\n", 1)
        table, rest = tail.split("### T4.9", 1)
        lines = [
            line
            + (
                " period_id |"
                if "Instrument |" in line
                else " --- |"
                if "---|" in line
                else " FY2025 |"
            )
            if line.startswith("|")
            else line
            for line in table.split("\n")
        ]
        register = (
            "\n### T4.14 Model Period Register\n\n"
            "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date "
            "| currency | unit |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
            f"| FY2025 | 2025 | 4 | year | 2025-01-01 | 2025-12-31 | {currency} "
            f"| {registered_unit} |\n"
        )
        return (
            head + "### T4.18 Debt instruments\n" + "\n".join(lines) + "### T4.9" + rest + register
        )

    return edit


def test_r1_a_dated_table_whose_period_unit_differs_withholds_the_unit(tmp_path):
    for name in ("same", "differs"):
        (tmp_path / name).mkdir()
    same = full_case(tmp_path / "same", dated_edit("thousands"))
    assert capital_unit(same) == "GBP thousands"
    assert capital_unit(full_case(tmp_path / "differs", dated_edit("millions"))) is None


@pytest.mark.parametrize(
    ("registered", "currency", "unit"),
    [
        ("", "EUR", None),
        ("millions", "", None),
        ("millions per share", "GBP", None),
        ("(millions)", "GBP", None),
        ("", "GBP", "GBP thousands"),
        ("thousands", "", "GBP thousands"),
        ("", "", "GBP thousands"),
    ],
)
def test_r1_a_dated_table_with_conflicting_or_unparsed_period_unit_withholds_the_unit(
    tmp_path, registered, currency, unit
):
    case = full_case(tmp_path, dated_edit(registered, currency))
    assert capital_unit(case) == unit


# --- H-3 / C-M2: currency and scale gating for EV solver and % EV --------------------------


def _capital(gathered):
    return payload_mod.build_payload(gathered)["capitalStructure"]


def test_ev_share_comparable_is_false_for_mixed_currency_capital_structure(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    gathered = snap.gather(snap.load_run(built.folder, built.stores.both()))
    capital = _capital(gathered)
    assert capital["evComparable"] is True
    assert capital["instruments"]
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_share_comparable_is_false_when_debt_scale_differs_from_model(tmp_path):
    gathered = full_case(
        tmp_path, one_currency("All money columns below are GBP thousands.", "GBP")
    )
    capital = _capital(gathered)
    assert capital["evComparable"] is True
    assert capital["unit"] == "GBP thousands"
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_share_comparable_is_false_for_monetary_entries_heading_only(tmp_path):
    gathered = full_case(
        tmp_path, one_currency("All monetary entries in this table are GBP millions.", "GBP")
    )
    capital = _capital(gathered)
    assert capital["evComparable"] is True
    assert capital["unit"] == "GBP millions"
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_share_comparable_is_false_on_retained_us_dollar_monetary_entries():
    raw = (LIVE / "distressed-CP-1-draft1.md").read_bytes()
    capital = _capital(direct(raw))
    assert capital["instruments"]
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_share_comparable_is_true_when_strict_principal_and_model_units_match(tmp_path):
    gathered = full_case(tmp_path, one_currency("All money columns below are GBP millions.", "GBP"))
    capital = _capital(gathered)
    assert capital["evComparable"] is True
    assert capital["unit"] == "GBP millions"
    assert capital["instruments"]
    assert all(inst["evShareComparable"] is True for inst in capital["instruments"])


def test_ev_comparable_is_false_when_active_ebitda_and_net_debt_units_differ(tmp_path):
    def edit(text: str) -> str:
        text = one_currency("All money columns below are GBP millions.", "GBP")(text)
        lines = text.split("\n")
        assert lines[15].startswith("| EBITDA (Adjusted) |")
        lines[15] = lines[15].replace("| GBP millions |", "| GBP thousands |")
        return "\n".join(lines)

    capital = _capital(full_case(tmp_path, edit))
    assert capital["ltmStructuringEbitda"] == "351.2"
    assert capital["netDebt"] == "1275.7"
    assert capital["evComparable"] is False
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_comparable_is_false_when_net_debt_unit_differs_from_model(tmp_path):
    def edit(text: str) -> str:
        text = one_currency("All money columns below are GBP millions.", "GBP")(text)
        head, heading, rest = text.partition("### Net debt data\n")
        assert heading
        return head + heading + rest.replace("| GBP millions |", "| GBP thousands |", 2)

    capital = _capital(full_case(tmp_path, edit))
    assert capital["ltmStructuringEbitda"] == "351.2"
    assert capital["netDebt"] == "1275.7"
    assert capital["evComparable"] is False
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_comparable_is_false_when_total_debt_unit_differs_from_model(tmp_path):
    def edit(text: str) -> str:
        text = one_currency("All money columns below are GBP millions.", "GBP")(text)
        lines = text.split("\n")
        assert lines[41].startswith("| Total Debt |")
        lines[41] = lines[41].replace("| GBP millions |", "| GBP thousands |")
        return "\n".join(lines)

    capital = _capital(full_case(tmp_path, edit))
    assert capital["totalDebt"] == "1450.0"
    assert capital["evComparable"] is False
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


def test_ev_comparable_tracks_computed_adj_ebitda_source_unit(tmp_path):
    case = cs.MODEL_CASES["interim"]
    built = cs.build_case(tmp_path / "ok", case)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    ok_cap = _capital(snapshot)
    assert ok_cap["ltmAdjEbitda"] == "308.0"
    assert ok_cap["evComparable"] is True

    def edit_unit(cell: snap.SnapshotCell) -> snap.SnapshotCell:
        if cell.block == "Financials" and cell.row == "EBITDA (Reported)" and cell.column == "Unit":
            return replace(cell, text="GBP thousands")
        return cell

    blocks = tuple(
        replace(block, cells=tuple(edit_unit(c) for c in block.cells)) for block in snapshot.blocks
    )
    bad_cap = _capital(replace(snapshot, blocks=blocks))
    assert bad_cap["ltmAdjEbitda"] == "308.0"
    assert bad_cap["evComparable"] is False


def test_ev_comparable_is_false_when_model_unit_is_missing():
    raw = (LIVE / "distressed-CP-1-draft1.md").read_text(encoding="utf-8")
    # Remove explicit units from the statements so Model.unit is empty while T4.18 stays US$m.
    gathered = direct(raw.replace("USD millions", "unit not stated").encode("utf-8"))
    capital = _capital(gathered)
    assert capital["evComparable"] is False
    assert all(inst["evShareComparable"] is False for inst in capital["instruments"])


@pytest.mark.parametrize(
    ("lease_unit", "expected"),
    [
        ("GBP millions", True),
        ("GBP thousands", False),
        ("USD millions", False),
        ("", False),
    ],
)
def test_ev_comparable_checks_finance_leases_unit_against_model(tmp_path, lease_unit, expected):
    def edit(text: str) -> str:
        text = one_currency("All money columns below are GBP millions.", "GBP")(text)
        lines = text.split("\n")
        (at,) = [i for i, line in enumerate(lines) if line.startswith("| Total Debt |")]
        lease_row = (
            f"| Finance leases | 10.0 | 8.0 | {lease_unit} | Reported | "
            "NBG_annual_2025.pdf, page 38 |"
        )
        lines.insert(at, lease_row)
        return "\n".join(lines)

    capital = _capital(full_case(tmp_path, edit))
    assert capital["financeLeases"] == "10.0"
    assert capital["evComparable"] is expected
