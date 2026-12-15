"""Keys for the C4 fix round (rulings RC32 to RC36, RC21d, RC2b, `.superpowers/sdd/credit-snapshot-
redesign/rulings-C.md`), from the C4 review's probes. SYNTHETIC cases (`credit_snapshot_case`
`CASES`, the retained TransDigm handoff as `tdg`, and three tiny inline handoffs); every expected
figure is worked by hand in `expected_workings.md` 13.10 and repeated in the comments here.
Slice R1 retired the `.xlsx` writer these keys were first written against: they now read the
interactive report's own data, the Model of `credit_snapshot_payload.build_payload` (what is drawn)
and `credit_snapshot_axis.project_snapshot_model` (the cells behind it, with their handoff text and
reason). Geometry is by label and written period column, never by an address.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NamedTuple

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_axis as axis
from deploy_workflow import credit_snapshot_payload as payload_mod

FIXTURES = cs.FIXTURES
UNIT_NOT_IN_HANDOFF = "unit not in handoff"
DASH = "\u2013"
FY2024 = "FY2024 / 2024-12-31"  # a period column as the handoff wrote it (RC1, RC37)
FY2025 = "FY2025 / 2025-12-31"


def figures(value: object) -> Iterator[float]:
    """Every number written in a string leaf of `value`, as a float."""
    for _, text in leaves(value):
        for found in re.findall(r"-?[0-9][0-9,]*(?:\.[0-9]+)?", text):
            yield float(found.replace(",", ""))


def leaves(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Every string leaf of a JSON value with where it is; a trace id is no text of the report."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key != "traceId":
                yield from leaves(item, f"{path}/{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from leaves(item, f"{path}/{index}")


class Cell(NamedTuple):
    """One Model cell: what the report draws (`display`, `value`), the reason it states, the cell
    behind it and its trace."""

    value: float | None
    display: str
    reason: str | None
    source: snap.SnapshotCell
    trace: dict[str, Any]
    trace_id: str


class Wb:
    """The Model of a snapshot as the report holds it: the drawn payload, the projected cells
    behind it by (block, row, column) and the trace of each drawn cell."""

    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.model = axis.project_snapshot_model(snapshot)
        self.payload = payload_mod.build_payload(snapshot)
        self.traces = self.payload["sources"]["traceById"]
        self.sources = defaultdict(list)
        for block in self.model.blocks:
            for cell in block.cells:
                self.sources[cell.block, cell.row, cell.column].append(cell)

    def rows(self, block):
        """The drawn rows of the Model section `block`."""
        return [
            row
            for section in self.payload["model"]["sections"]
            if section["title"] == block
            for row in section["rows"]
        ]

    def find(self, block, row, column):
        """The drawn cell of (block, row, column); None where the report draws none (a gap line,
        or a row whose label the report renamed)."""
        found = [r for r in self.rows(block) if r["label"] == row]
        return found[0]["cells"].get(column) if len(found) == 1 else None

    def drawn(self, block, row, column):
        cell = self.find(block, row, column)
        assert cell is not None, f"the Model draws no cell for {block} > {row} > {column}"
        return cell

    def cell(self, block, row, column):
        found = self.sources.get((block, row, column), [])
        assert len(found) == 1, f"the Model holds {len(found)} cells for {block} > {row} > {column}"
        drawn = self.drawn(block, row, column)
        value = None if drawn["value"] is None else float(drawn["value"])
        return Cell(
            value, drawn["display"], drawn["reason"], found[0], self.traces[drawn["traceId"]],
            drawn["traceId"],
        )  # fmt: skip

    def labels(self):
        """Every row label the Model draws, with its unit."""
        return [
            text
            for section in self.payload["model"]["sections"]
            for row in section["rows"]
            for text in (row["label"], row["display"], row["unit"])
            if text is not None
        ]

    def numbers(self, *also):
        """Every number in a figure cell of the drawn Model, and in each `also` part of the payload
        (a figure the Model grid has no period column for is drawn there)."""
        return {
            float(c["value"])
            for section in self.payload["model"]["sections"]
            for row in section["rows"]
            for c in row["cells"].values()
            if c["value"] is not None
        } | set(figures([self.payload[part] for part in also]))

    def outside_model(self):
        """The payload without its Model and Sources: every other thing the report draws."""
        return {k: v for k, v in self.payload.items() if k not in ("model", "sources")}


def of_case(name, tmp_path, handoff=None):
    case = cs.CASES[name]
    if handoff is not None:
        case = replace(case, handoffs={**case.handoffs, "CP-1": handoff})
    built = cs.build_case(tmp_path, case)
    return Wb(snap.gather(snap.load_run(built.folder, built.stores.both())))


def of_handoffs(**handoffs):
    run = snap.SnapshotRun(
        issuer="N plc",
        as_of="2026-03-31",
        pathway="credit_snapshot",
        run_id="synthetic-fix",
        handoffs={k.replace("_", "-"): v.encode() for k, v in handoffs.items()},
        context=None,
        references=(),
    )
    return Wb(snap.gather(run))


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    return of_case("full", tmp_path_factory.mktemp("full"))


@pytest.fixture(scope="module")
def tdg(tmp_path_factory):
    return of_case("full", tmp_path_factory.mktemp("tdg"), cs.TDG_CP1)


# --- RC32: Revenue is the method's own fixed label ------------------------------------------------


def test_revenue_is_read_into_its_template_row_and_feeds_the_revenue_ratios(full):
    """RC32, case `full` (Revenue FY2024 1,180.0, FY2025 1,234.5; Gross profit FY2025 676.0, FY2024
    `–`). Revenue YoY FY2025 = 1,234.5 / 1,180.0 - 1 = 54.5 / 1,180.0 = 0.046186; Gross profit
    margin FY2025 = 676.0 / 1,234.5 = 0.547590; FY2024 has no gross profit. `Revenue` is not
    repeated under As reported."""
    assert full.cell("Income statement", "Revenue", FY2024).value == 1180.0
    assert full.cell("Income statement", "Revenue", FY2025).value == 1234.5
    assert full.cell("Income statement", "Revenue YoY", FY2025).value == pytest.approx(0.046186)
    assert full.cell("Income statement", "Gross profit margin", FY2025).value == pytest.approx(
        0.54759
    )
    no_margin = full.cell("Income statement", "Gross profit margin", FY2024)
    assert (no_margin.value, no_margin.display) == (None, DASH)
    assert ("As reported", "Revenue", FY2025) not in full.sources
    assert ("As reported", "Revenues, net", FY2025) in full.sources  # no synonym is merged in


# --- RC33: the instrument table is kept in As reported --------------------------------------------

ATTRIBUTES = (
    "Carrying Value", "Commitment", "Reporting Currency Amount", "FX Rate", "Spread (bps)",
    "Floor (bps)", "Annual Amortisation",
)  # fmt: skip


def instrument_figures(path):
    """(instrument, attribute) -> the number the T4.18 table writes, read from the handoff text."""
    lines = path.read_text("utf-8").splitlines()
    head = next(i for i, ln in enumerate(lines) if ln.startswith("### T4.18"))
    rows = []
    for ln in lines[head:]:
        if ln.startswith("|"):
            rows.append(ln)
        elif rows:
            break
    names = [c.strip() for c in rows[0].strip("|").split("|")]
    out = {}
    for row in rows[2:]:
        cells = [c.strip() for c in row.strip("|").split("|")]
        for attribute in ATTRIBUTES:
            if attribute in names and re.fullmatch(
                r"-?[0-9][0-9,]*(\.[0-9]+)?", cells[names.index(attribute)]
            ):
                out[cells[0], attribute] = float(cells[names.index(attribute)].replace(",", ""))
    return out


@pytest.mark.parametrize(("case", "path"), [("full", cs.HANDOFFS / "CP-1.md"), ("tdg", cs.TDG_CP1)])
def test_every_instrument_attribute_figure_is_drawn_in_the_as_reported_debt_table(
    case, path, full, tdg
):
    """RC33 (amends RC6): one drawn figure per instrument and attribute the handoff writes.
    `full`: carrying values 588.0, 349.1, 495.0 and 80.0, reporting-currency amounts 472.5, 350.0,
    430.0 and 80.0, FX rates 0.7875, 1.0 and 0.86, spreads 375, 250 and 175, floor 50,
    amortisation 6.0, commitment 150.0 and 100.0 (each as the table writes it). TransDigm: the
    650 commitment of the securitisation facility and the `Financing cost adjustment` -188 among
    them. A figure counts as drawn when a Model row or a capital-structure instrument named for
    the instrument holds it (the writer's column-header binding has no counterpart in the
    report)."""
    book = full if case == "full" else tdg
    expected = instrument_figures(path)
    assert len(expected) > 10
    named = {}
    for instrument, _ in expected:
        rows = [r for s in book.payload["model"]["sections"] for r in s["rows"]]
        held = [r["cells"] for r in rows if r["label"].startswith(instrument)]
        held += [
            {k: v for k, v in i.items() if k not in ("id", "name", "traceId", "maturity")}
            for i in book.payload["capitalStructure"]["instruments"]
            if i["name"].startswith(instrument)
        ]
        held += [
            r["cells"]
            for t in book.payload["model"]["asReportedTables"]
            for r in t["rows"]
            if r["label"].startswith(instrument)
        ]
        named[instrument] = set(figures(held))
    missing = [
        (instrument, attribute, number)
        for (instrument, attribute), number in expected.items()
        if number not in named[instrument]
    ]
    assert missing == []


# --- RC21d: a stated gap is drawn as its text -----------------------------------------------------

NOT_CALCULABLE = "Not calculable: no FY2024 cash interest"


# RC1, RC37: As reported cells keep the column as written; the grid header is compact (RC36)
WRITTEN_FY2024 = FY2024


def test_a_register_gap_written_as_text_is_drawn_as_that_text_on_the_model_and_the_snapshot(full):
    """RC21d, case `full`: the register's FY2024 `EBITDA / cash interest` and `Adjusted EBITDA /
    cash interest` are `Not calculable: no FY2024 cash interest`. RD40, RD47c as the interactive
    report holds them: the Model's As reported cell is no figure (no value) and its stated text is
    the cell's display, exactly; its trace keeps the text as written, kind copied. Nothing else
    the report draws (header, KPI tiles, capital structure, narrative, scorecard) carries the text,
    so it lives on the Model and its trace alone (key fix 11)."""
    drawn = [path for path, text in leaves(full.outside_model()) if NOT_CALCULABLE in text]
    assert drawn == [], drawn
    for label in ("EBITDA / cash interest", "Adjusted EBITDA / cash interest"):
        cell = full.cell("As reported", label, WRITTEN_FY2024)
        assert (cell.value, cell.display) == (None, NOT_CALCULABLE), label
        assert (cell.source.kind, cell.source.text) == ("copied", NOT_CALCULABLE), cell.source
        assert (cell.trace["kind"], cell.trace["written"]) == ("copied", NOT_CALCULABLE), label


# --- RC39: the Net debt table's repeated measures -------------------------------------------------


def test_the_net_debt_tables_gross_debt_is_not_drawn_again_and_the_snapshot_links_total_debt(full):
    """RC39, 13.3 item 20, case `full`: Net debt data `Gross debt` FY2025 1,450.0 equals T4.6 `Total
    Debt` FY2025 1,450.0, so As reported holds no `Gross debt` row and the Balance sheet `Total
    debt` FY2025 carries the figure. Key fix 11 (CS-R9, RD14: the Financials `Gross debt` row is no
    longer drawn): the capital structure's total debt is that figure, 1,450.0."""
    assert not [key for key in full.sources if key[:2] == ("As reported", "Gross debt")]
    assert not [r for r in full.rows("As reported") if r["label"] == "Gross debt"]
    assert full.cell("Balance sheet", "Total debt", FY2025).value == 1450.0
    assert float(full.payload["capitalStructure"]["totalDebt"]) == 1450.0


NET_DEBT_DIFFERS = """### T4.6 Balance sheet

| Line item | FY2025 | Unit | Basis |
|---|---|---|---|
| Total Debt | 1,450.0 | GBP millions | Calculated sum of debt lines |

### Net debt data

| Period | Gross debt | Cash | Net debt | Reporting unit | Basis and limitation |
|---|---|---|---|---|---|
| FY2025 / 2025-12-31 | 1,500.0 | 174.3 | 1,325.7 | GBP millions | Includes leases. |
"""


def test_a_net_debt_gross_debt_that_differs_from_total_debt_keeps_its_as_reported_row():
    """RC39, nothing lost: Net debt data `Gross debt` 1,500.0 is not T4.6 `Total Debt` 1,450.0, so
    the Model keeps both figures, the 1,450.0 on the Balance sheet and the 1,500.0 under As
    reported `Gross debt`."""
    book = of_handoffs(CP_1=NET_DEBT_DIFFERS)
    assert book.cell("Balance sheet", "Total debt", FY2025).value == 1450.0
    assert book.cell("As reported", "Gross debt", FY2025).value == 1500.0


def net_debt_clash(measure_line):
    """T4.6 in GBP millions and a Net debt table in USD millions, equal digits (D70)."""
    return (
        "### T4.6 Balance sheet\n\n| Line item | FY2025 | Unit | Basis |\n|---|---|---|---|\n"
        "| Total Debt | 1,450.0 | GBP millions | Calc |\n"
        "| Cash & Equivalents | 174.3 | GBP millions | Reported |\n\n"
        "### Net debt data\n\n"
        "| Period | Gross debt | Cash | Net debt | Reporting unit | Basis and limitation |\n"
        "|---|---|---|---|---|---|\n" + measure_line + "\n"
    )


NET_DEBT_USD = "| FY2025 / 2025-12-31 | 1,450.0 | 174.3 | 1,275.7 | USD millions | x |"


@pytest.mark.parametrize(
    ("measure", "twin", "digits"), [("Cash", "Cash", 174.3), ("Gross debt", "Total debt", 1450.0)]
)
def test_a_net_debt_measure_in_another_currency_is_kept_and_not_linked_to_the_balance_sheet(
    measure, twin, digits
):
    """D70, RC2b, RC39, 13.3 item 20: the Balance sheet is GBP millions, the Net debt table USD
    millions, and the digits agree (Cash 174.3; Gross debt 1,450.0 against Total debt 1,450.0). A
    figure in another currency is not a repeat. (1) The USD figure stays on the Model under As
    reported with its own `USD millions` unit; (2) the GBP twin keeps the GBP Balance sheet cell,
    a different cell with equal digits, traced to T4.6; (3) nothing else the report draws (KPI
    tiles, capital structure) refers to the USD figure's trace (key fix 11)."""
    book = of_handoffs(CP_1=net_debt_clash(NET_DEBT_USD))
    kept = book.cell("As reported", measure, FY2025)
    assert kept.value == digits, "the USD figure is dropped from the Model"
    (row,) = [r for r in book.rows("As reported") if r["label"] == measure]
    assert row["unit"] == "USD millions"
    assert kept.source.text.replace(",", "") == f"{digits}"
    gbp = book.cell("Balance sheet", twin, FY2025)
    assert gbp.value == digits  # the GBP figure is a different one with equal digits
    assert gbp.trace_id != kept.trace_id
    assert (gbp.trace["section"], kept.trace["section"]) == ("T4.6 Balance sheet", "Net debt data")
    (balance,) = [r for r in book.rows("Balance sheet") if r["label"] == twin]
    assert balance["unit"] == "GBP millions"
    elsewhere = set(re.findall(r'"traceId": "(t[0-9]+)"', json.dumps(book.outside_model())))
    assert kept.trace_id not in elsewhere, "a card of the report mirrors the USD figure"
    if measure == "Cash":
        assert book.payload["kpis"]["liquidity"]["traceId"] == gbp.trace_id  # the GBP row's mirror


# --- RC40: computed ratio display formats ---------------------------------------------------------

PERCENT, MULTIPLE, DAYS = "percent", "multiple", "days"
PERCENT_ROW = re.compile(r"YoY$|margin$| to revenue$|^FCF to debt$|^Cash tax rate$")
MULTIPLE_ROW = re.compile(r"leverage|^Interest cover|multiple$|^Total-debt Multiple$")
DAYS_ROW = re.compile(r"^(DSO|DSI|DPO)$")


def ruled_format(row):
    """RC40: the display kind a computed Model cell of this row label takes, else None."""
    for pattern, shown in ((PERCENT_ROW, PERCENT), (MULTIPLE_ROW, MULTIPLE), (DAYS_ROW, DAYS)):
        if pattern.search(row):
            return shown
    return None


def displayed(kind, value):
    """RC40: how a stored `value` reads in `kind`, worked here from the old number formats
    `0.0%;(0.0%)`, `0.00"x";(0.00"x")` and `0;(0)` (half up, a negative in brackets)."""
    number = Decimal(value) * (100 if kind == PERCENT else 1)
    places = {PERCENT: "0.1", MULTIPLE: "0.01", DAYS: "1"}[kind]
    text = f"{abs(number).quantize(Decimal(places), ROUND_HALF_UP):f}"
    text += {PERCENT: "%", MULTIPLE: "x", DAYS: ""}[kind]
    return f"({text})" if number < 0 and set(text) - set("0.%x") else text


def model_cases(tmp_path):
    interim = cs.build_case(tmp_path / "interim", cs.MODEL_CASES["interim"])
    yield "interim", Wb(snap.gather(snap.load_run(interim.folder, interim.stores.both())))
    yield "tdg_cp1", of_case("full", tmp_path / "tdg", cs.TDG_CP1)


def test_computed_ratios_show_as_percent_multiple_and_days_with_the_values_unchanged(tmp_path):
    """RC40 (owner D71): display only. A computed percent quantity reads `4.6%` (negative `(4.6%)`),
    a multiple `3.63x`, a day count `45`, on the Model. The stored value is not rescaled: interim
    Gross profit margin Q1 2024 stays a fraction below 1. A written Total leverage or Interest
    cover figure takes its row's ratio format too (RD28, RD34a: written or computed; the value is
    unchanged). The old keys' Snapshot `=Model!` mirrors have no counterpart: the report draws a
    Model cell once."""
    checked = 0
    for name, book in model_cases(tmp_path):
        ruled = 0
        for (block, row, column), cells in book.sources.items():
            for found in cells:
                cell = book.find(block, row, column)
                if cell is None or cell["value"] is None:
                    continue
                if found.kind == "computed" and ruled_format(row):
                    shown = displayed(ruled_format(row), cell["value"])
                    assert cell["display"].replace(",", "") == shown, (name, block, row, cell)
                    ruled += 1
                    checked += 1
                elif found.kind == "copied" and row in ("Total leverage", "Interest cover"):
                    assert cell["display"] == displayed(MULTIPLE, cell["value"]), (name, block, row)
        assert ruled, name
        if name == "interim":
            margin = book.cell("Income statement", "Gross profit margin", "Q1 2024")
            assert 0 < margin.value < 1  # stored as a fraction, shown as a percent
    assert checked > 100


# --- RC41: growth declines in red -----------------------------------------------------------------


def test_every_model_growth_cell_shows_its_value_unchanged_as_a_percent(tmp_path):
    """RC41 (owner, 2026-12-03), what the data of the report still carries: a Model YoY cell
    (Revenue, segment, Gross profit, Adj. EBITDA) or a revenue-growth driver cell is a figure
    the report draws as a percent row, a decline in brackets, and the RC40 value is as before (a
    YoY cell reads `0.0%;(0.0%)`). The font colour of a decline is the front end's, not the
    data's, and no test of it exists there yet (dropped here, reported)."""
    covered = 0
    for name, book in model_cases(tmp_path):
        growth = [
            (block, row, column)
            for (block, row, column), cells in book.sources.items()
            for found in cells
            if found.kind in ("computed", "copied")
            and (row.endswith("YoY") or (block == "Assumptions" and row == "Revenue growth"))
            and (book.find(block, row, column) or {"value": None})["value"] is not None
        ]
        assert growth, name
        for block, row, column in growth:
            cell = book.drawn(block, row, column)
            if row.endswith("YoY"):
                assert cell["display"] == displayed(PERCENT, cell["value"]), (name, row, column)
                assert [r["formatKind"] for r in book.rows(block) if r["label"] == row] == [
                    "percent"
                ], (name, row)
            if float(cell["value"]) < 0:
                assert cell["display"].startswith("("), (name, row, column, "a decline")
            covered += 1
    assert covered > 20


# --- RC2b: a currency that differs from the corner ------------------------------------------------


def test_a_facility_in_another_currency_than_the_corner_carries_its_currency_in_its_label(full):
    """RC2b, case `full` (corner `GBP millions`): Term Loan B is USD and the 2032 notes EUR, so
    their rows read `Term Loan B` with the unit `USD m` and `6.25% Senior Notes 2032` with `EUR m`
    (the report draws the currency as the row's own unit, no longer inside the label); the GBP
    rows keep their names and carry no unit of their own."""
    named = {
        row["label"]: row["unit"]
        for row in full.rows("Balance sheet")
        if row["label"].startswith(("Term Loan B", "6.25%", "4.50%", "Revolving"))
    }
    assert named == {
        "Term Loan B": "USD m",
        "6.25% Senior Notes 2032": "EUR m",
        "4.50% Senior Notes 2030": None,
        "Revolving Credit Facility": None,
    }


# --- RC35: writer completeness --------------------------------------------------------------------

NO_STATEMENTS = (
    "### Chart data: EBITDA bridge\n"
    "| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |\n"
    "|---|---:|---|---|---|\n"
    "| Reported EBITDA | 100 | Not applicable | USD millions | Opening EBITDA. |\n"
    "| Other label one | 20 | AB-1 | USD millions | Signed adjustment. |\n"
    "| Different description | 30 | AB-2 | USD millions | Signed adjustment. |\n"
    "| Negative adjustment | -5 | AB-3 | USD millions | Signed adjustment. |\n"
    "| EBITDA As Defined | 145 | Not applicable | USD millions | Closing EBITDA. |\n"
)
NO_STATEMENTS_1D = (
    "### T1D.1 Add-Back Register\n| Add-Back ID | Description | Amount | Reporting unit |\n"
    "|---|---|---:|---|\n"
    "| AB-1 | Description does not match bridge | 20 | USD millions |\n"
    "| AB-2 | Another CP-1D description | 30 | USD millions |\n"
    "| AB-3 | Negative claimed adjustment | -5 | USD millions |\n"
    "### T1D.2 Achievability Assessment\n"
    "| Add-Back ID | Run-Rate Claimed | Realized To Date | Assessment | Reporting unit |\n"
    "|---|---:|---:|---|---|\n"
    "| AB-1 | 20 | 20 | Supported | USD millions |\n"
    "| AB-2 | 30 | 10 | Challenged | USD millions |\n"
    "| AB-3 | -5 | -2 | Challenged | USD millions |\n"
)


def test_a_handoff_with_a_bridge_and_no_statements_keeps_every_bridge_figure_on_the_model():
    """RC35 (H1): no period column exists, yet the five bridge figures the handoff writes (100, 20,
    30, -5, 145) are each drawn, in the report's EBITDA bridge (the Model grid has no column for
    them now, so the workbook's `Bridge` column under As reported has no counterpart)."""
    book = of_handoffs(CP_1=NO_STATEMENTS, CP_1D=NO_STATEMENTS_1D)
    assert {100.0, 20.0, 30.0, -5.0, 145.0} <= book.numbers("ebitdaBridge")


def test_an_unperioded_instrument_table_keeps_its_principals_on_the_model():
    """RC35 (H1): a T4.18 table with no period register (Alpha 111, Beta 222): both principals are
    drawn, as the outstanding of the report's capital structure instruments."""
    table = (
        "# Northbridge\n### T4.18 Debt facilities\n\n| Rank | Instrument | Principal |\n"
        "|---|---|---|\n"
        "| Senior | Alpha | 111 |\n| Senior | Beta | 222 |\n"
    )
    assert {111.0, 222.0} <= of_handoffs(CP_1=table).numbers("model")


def test_an_absent_model_table_keeps_a_gap_line_and_its_reason(full):
    """RC35 (M2), CS-R2, RD23, RD41, RD41a, what the projection of the Model still holds: `full`
    has no T4.10 register, so the Model's Credit metrics block holds one gap line, `The Operating
    KPIs table could not be read.`, whose reason (the register missing) is kept on the cell and as
    a Sources `register` row of the report. Dropped with the workbook layout: the three section
    heads with `Not available for this run.` below each, and the T4.16 and T4.17 reasons (no
    gap line is projected for them now)."""
    lines = [
        found
        for rows in full.sources.values()
        for found in rows
        if found.kind == "gap" and found.column in ("Text", "Bridge")
    ]
    assert [(f.block, f.row, f.text) for f in lines] == [
        ("Credit metrics", "Gap", "The Operating KPIs table could not be read.")
    ], lines
    assert "T4.10" in str(lines[0].written)
    register = [
        r
        for r in full.payload["sources"]["register"]
        if r["kind"] == "gap" and r["row"] == "Gap" and "T4.10" in str(r["written"])
    ]
    assert len(register) == 1, register


def test_tdg_rows_carry_no_unit_suffix_when_the_units_are_one_unit_and_none_is_a_gap_reason(tdg):
    """RC35 (M3), RC24: the TransDigm statements say `USD millions` and the Net debt table `US$m`,
    one unit: Adj. EBITDA (income statement and cash flow) and Net debt are drawn with no
    `(US$m)` suffix (the projection holds no row suffix for them)."""
    for block, row in (
        ("Income statement", "Adj. EBITDA"),
        ("Cash flow", "Adj. EBITDA"),
        ("Balance sheet", "Net debt"),
    ):
        assert [r["label"] for r in tdg.rows(block) if r["label"] == row] == [row]
        assert (block, row) not in tdg.model.row_suffixes


def test_a_gap_reason_is_never_drawn_as_a_unit(tmp_path):
    """RC35 (M3): in `no_scorecard` Net debt reads `Net debt (unit not in handoff)` today; no row
    label, display or unit may carry a gap reason as its unit."""
    book = of_case("no_scorecard", tmp_path)
    assert [v for v in book.labels() if UNIT_NOT_IN_HANDOFF in v] == []


def test_no_tdg_row_is_drawn_twice(tdg):
    """RC35 (L4): a row that shares both its folded label and its figures with another is drawn
    twice. The retained handoff has two such pairs by design (the same caption in the income and
    cash-flow statements: refinancing costs and net income); `Cash` is not one of them."""
    seen = defaultdict(list)
    for section in tdg.payload["model"]["sections"]:
        for row in section["rows"]:
            numbers = tuple(
                float(c["value"]) for c in row["cells"].values() if c["value"] is not None
            )
            if numbers:
                seen[re.sub(r"\s+", " ", row["label"].casefold()).strip(), numbers].append(
                    row["id"]
                )
    assert sorted(label for (label, _), rows in seen.items() if len(rows) > 1) == [
        "net income",
        "refinancing costs",
    ]


# Key fix 11 (RD14, CS-R9, CS-R10, CS-R15, RD23): the base Snapshot's cells moved with PR D, so the
# frozen file is compared by value, not by address. A base value must be drawn by the interactive
# report (ICS-1: the payload outside `sources`), or be one of these, each by its ruling.
# Data the Snapshot no longer draws and Sources keeps (the value must be on a Sources row):
BASE_DATA_ON_SOURCES = {
    # RD23: a cell gap shows `–`, its reason is on Sources
    *("needs add-back ids in the bridge", "not in handoff", "no peers named"),
    *("Strengths and weaknesses are not in this run.", "The credit scorecard is not in this run."),
    # CS-R10 (not drawn, kept on a Sources context row): status, why it matters, credit impact,
    # the rating dates
    *("Expected", "Pending", "Signals a debt-funded step up in borrowing."),
    *("Leaves the 2027 term loan unrefinanced.", "2026-03-10", "2026-03-12"),
    # ICS-1 (R1): the report draws its own card text and instrument and operating-model rows; these
    # base passages and words are kept in its traces and register (the Evidence), not drawn
    *("Revenue rose 4.6% on aftermarket growth, with new equipment sales flat.",),
    "Reported EBITDA rose 4.8%, and the issuer's add-backs widened the adjusted figure by 38.8.",
    *("Cash interest paid was 61.2 in FY2025; the FY2024 figure was not extracted.",),
    *("Order backlog", "Aftermarket share of sales", "GBP 640.0m", "Reported", "Estimated"),
    *(
        "Gives visibility on near-term revenue.",
        "Aftermarket sales are steadier than new equipment.",
    ),
    *("Term loan", "Reported EBITDA", "38%"),
}
# Dropped by ruling, not kept on Sources: CS-R10 draws a shareholder as `Owner / class: Economic
# interest` and nothing else (the credit-relevance sentence is not drawn); RC35 M3 never draws a
# gap reason as a unit, so `unit not in handoff` has no cell.
BASE_TEXT_DROPPED = {
    "The sponsor can direct financial policy.",
    "The free float limits the sponsor's room to add debt.",
    "unit not in handoff",
    "Majority",  # CS-R10: the shareholder's Control column is not drawn (its two values)
    "None",
}
# The workbook's own headings, column titles, legend and title: the report holds these as the keys
# and structure of its payload and the headings of its own components, not as data.
BASE_LAYOUT_TEXT = {
    *("% EV", "1M move", "YTD move", "Amount", "Analyst view", "Ask", "Bid", "Assessments"),
    *("Bloomberg ID", "Business description", "Capital structure", "Classification", "Confirm"),
    *("Country", "Coupon or Margin", "Credit Score", "Currency", "Date / window", "Description"),
    *("Drawn", "EBITDA bridge", "EV currency", "EV multiple (times)", "EV period", "Event"),
    *("Enterprise value", "Equity input unit", "Equity value", "Facility rating", "Financials"),
    *("Equity value (selected net debt reporting unit)", "FIGI", "Fitch", "Guidance"),
    *("Held to MW", "Historical performance", "Index", "Instrument", "Investment thesis"),
    *("Issuer", "Issuer ID", "Less unrealised add-backs", "Level (bp)", "Measure", "Moody's"),
    *("Net debt reporting unit unavailable", "Operating driver", "Operating model", "Pathway"),
    *("Peers", "Period", "Price", "Principal", "Proposed recommendation", "Ranking", "S&P"),
    *("Rating bucket", "Recommendation", "Reporting unit", "Run date", "Run kind", "Scorecard"),
    *("Shareholders", "Spread (bps)", "Step", "Strengths", "Thesis", "Threshold / Signal"),
    *("Transaction summary", "Trigger", "Type", "Value", "View", "Weaknesses", "Weight (%)"),
    *("Dotted cells are for the analyst. Every cell is listed on the Sources sheet.",),
    *("Northbridge Holdings plc: Credit Snapshot", "▲", "▼"),
}
# Words that named a base row, column or block and are not data: the Snapshot's blocks and rows were
# renamed, folded into one table or dropped (CS-1, CS-R9, CS-R10, CS-R15; RD10, RD14: the Financials
# rows with their unit suffixes, the Totals block and the two relative value blocks are gone).
BASE_LABELS_REDRAWN = {
    *("Header", "Key figures", "Reading", "Direction", "Credit Direction", "Corporate ratings"),
    *("Near-term events", "Strengths and weaknesses", "Monitoring triggers", "New issue"),
    *("Capital structure totals", "EBITDA measures", "Relative value: loans"),
    *("Relative value: bonds", "Peer issuer", "Peer 1", "Peer 2", "Peer 3", "Peer 4", "Peer 5"),
    *("Why It Matters", "Credit Impact", "Owner / class", "Economic interest", "Control"),
    *("Outlook", "Rating", "As of", "Size (m)", "Talk spread low (bps)", "px"),
    *("Talk spread high (bps)", "Index median (bp)", "Direction"),
    *("EBITDA (Reported)", "EBITDA (Adjusted)", "Gross debt", "Senior debt", "Senior leverage"),
    *("Unsecured leverage", "Pro forma interest", "Pro forma interest cover", "Liquidity (cash)"),
    *("Net Cash from Operating Activities", "Net Cash Change", "Cash & Equivalents", "Total Debt"),
    *("FY2025 / 2025-12-31", "FY2024 / 2024-12-31", "Cash, FY2025 / 2025-12-31"),
    # RD30: the Historical performance heads are gone; the passages are lines of one card
    *("Bottom line 1", "Bottom line 2", "Key findings 1", "Key findings 2", "Key findings 3"),
    *("Net debt / EBITDA, FY2025 / 2025-12-31", "EBITDA / cash interest, FY2025 / 2025-12-31"),
}


# RD40: the texts a module writes to say a figure is missing (the key's own copy of the ruling; a
# level `Not scored` keeps its reason, RD44, and is pinned in the layout key)
BASE_MARKER = re.compile(
    r"^(Not supplied|Not applicable|Not calculable)|^(–|n\.a\.)$|source dash", re.IGNORECASE
)  # RD50(i): case-insensitive; delivery's `not applicable` is a marker too (RD51(a))


def drawn_values(payload):
    """Everything the report draws, as the frozen base's cell values read: each text, each plain
    figure of a text as the number the base cell held (`1,234.5` as 1234.5), and, for a number the
    report draws inside a sentence or label (`EUR 400`), every number written in a text."""
    shown, text, tokens = set(), [], set()

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key != "traceId":
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            shown.add(value)
            text.append(value)
            if re.fullmatch(r"-?[0-9][0-9,]*(\.[0-9]+)?", value):
                shown.add(float(value.replace(",", "")))
            tokens.update(
                float(t.replace(",", "")) for t in re.findall(r"[0-9][0-9,]*(?:\.[0-9]+)?", value)
            )
        elif isinstance(value, int | float) and not isinstance(value, bool):
            shown.add(float(value))

    walk({k: v for k, v in payload.items() if k != "sources"})
    return shown, text, tokens


def kept_texts(payload):
    """What the report keeps beyond what it draws: the handoff text of every trace and register
    row, as written, and the reason a gap states."""
    sources = payload["sources"]
    texts = []
    for entry in sources["traceById"].values():
        texts += [entry[k] for k in ("written", "reason", "basis") if entry[k]]
    texts += [r["written"] for r in sources["register"] if r["written"]]
    return texts


def gap_marker_kept(value, shown, kept) -> bool | None:
    """RD40, RD47c, RD44: None when the frozen base value is no gap marker. A marker the base
    drew is still in the report, exactly, as a drawn text or as the text its trace keeps; a level
    `Not scored` is kept the same way."""
    if not isinstance(value, str):
        return None
    if BASE_MARKER.search(value) or value == "Not scored":
        return value in shown or value in kept
    return None


@pytest.mark.parametrize("name", ["no_scorecard", "full"])
def test_the_snapshot_sheet_shows_what_the_base_showed(name, tmp_path):
    """RC35 (L1), key fix 11: every value of the base commit d27292996's Snapshot, frozen in
    `base_snapshot_values_<case>.json` (built from that commit's writer), is still shown by the
    interactive report (any text or figure of its payload outside `sources`), or is a reason or a
    not-drawn value kept in the report's traces and register, or a label the redesign renamed or
    dropped (the two sets above, each by its ruling). A formula string of the base names base
    addresses, so it is exempt (the formulas key pins formulas)."""
    book = of_case(name, tmp_path)
    frozen = json.loads((FIXTURES / f"base_snapshot_values_{name}.json").read_text("utf-8"))
    shown, text, tokens = drawn_values(book.payload)
    blob = "\n".join(text)
    kept_list = kept_texts(book.payload)
    kept = "\n".join(kept_list)
    lost = []
    for coordinate, value in frozen.items():
        if isinstance(value, str) and value.startswith("FORMULA "):
            continue
        marked = gap_marker_kept(value, shown, set(kept_list))
        if marked is not None:
            lost += [] if marked else [(coordinate, value)]
            continue
        if value in shown or (isinstance(value, str) and value in blob):
            continue
        if isinstance(value, int | float) and float(value) in tokens:
            continue
        if value in BASE_DATA_ON_SOURCES and value in kept:
            continue
        if value in BASE_LABELS_REDRAWN or value in BASE_TEXT_DROPPED or value in BASE_LAYOUT_TEXT:
            continue
        lost.append((coordinate, value))
    assert lost == [], lost


SAVINGS_1D = (
    "# N plc\n## Findings\n### T1D.1 Add-Back Register\n\n| Add-Back ID | Description |\n"
    "| --- | --- |\n"
    "| AB-1 | Operations |\n| AB-2 | Procurement |\n"
)


def savings(second_id):
    cp1 = (
        "# N plc\n## Findings\n### T4.14 Model Period Register\n\n"
        "| period_id | fiscal_year | period_type | start_date | end_date | currency | unit |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
        "| prior | 2024 | FY | 2024-01-01 | 2024-12-31 | USD | millions |\n"
        "| annual | 2025 | FY | 2025-01-01 | 2025-12-31 | USD | millions |\n\n"
        "### T4.17 Adjusted EBITDA Bridge\n\n| addback_label | Add-Back ID | period_id | value |\n"
        "| --- | --- | --- | --- |\n| Savings | AB-1 | prior | 18 |\n"
        "| Savings | AB-1 | annual | 20 |\n"
        f"| Savings | {second_id} | annual | 30 |\n"
    )
    return of_handoffs(CP_1=cp1, CP_1D=SAVINGS_1D)


@pytest.mark.parametrize("second_id", ["AB-2", "AB-1"])
def test_two_add_backs_captioned_alike_keep_their_own_figures_and_traces(second_id):
    """RC35 (L3): AB-1 (Savings, 18 in FY2024 and 20 in FY2025) and AB-2 (also `Savings`, 30 in
    FY2025): all three amounts are on the Model, in cells whose Sources rows name different
    lines of the handoff (one trace per add-back and period)."""
    book = savings(second_id)
    assert {18.0, 20.0, 30.0} <= book.numbers()
    traces = {}
    for section in book.payload["model"]["sections"]:
        for row in section["rows"]:
            for period, cell in row["cells"].items():
                if cell["value"] is not None and float(cell["value"]) in (18, 20, 30):
                    entry = book.traces[cell["traceId"]]
                    if entry["line"]:
                        traces[float(cell["value"])] = (entry["line"], (row["id"], period))
    assert sorted(traces) == [18, 20, 30]
    assert len({line for line, _ in traces.values()}) == 3
    assert len({cell for _, cell in traces.values()}) == 3


# --- RC36: header row two -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case", "labels"), [("full", ["FY2024", "FY2025"]), ("tdg", ["FY2023", "FY2024", "FY2025"])]
)
def test_header_row_two_shows_compact_labels_and_sources_keeps_the_written_label_and_dates(
    case, labels, full, tdg
):
    """RC36: the report's period `label` keeps the written `FY2025 / 2025-12-31` with its dates and
    its `compactLabel` is the short `FY25` (the workbook's `FY2025` header is the label's first
    part); the period's end date is the written one. TransDigm's fiscal years
    end 2023-09-30, 2024-09-30 and (the forecast base) none printed for FY2025 beyond the
    statements: its first two are checked against their printed ends."""
    book = full if case == "full" else tdg
    periods = book.payload["model"]["periods"]
    count = len(labels) if case == "full" else 2
    assert [p["label"].partition(" / ")[0] for p in periods[:count]] == labels[:count]
    assert [p["compactLabel"] for p in periods[:count]] == [f"FY{x[-2:]}" for x in labels[:count]]
    ends = {
        "full": {"FY2024": "2024-12-31", "FY2025": "2025-12-31"},
        "tdg": {"FY2023": "2023-09-30", "FY2024": "2024-09-30"},
    }[case]
    for label, end in ends.items():
        written = [p["label"] for p in periods if p["label"].startswith(label)]
        assert len(written) == 1 and end in written[0], (label, end, written)
        assert [p["endDate"] for p in periods if p["label"].startswith(label)] == [end]


def test_ltm_leverage_refuses_cross_currency_when_ytd_column_has_no_own_unit(tmp_path):
    """LTM total leverage refuses when trailing 4Q EBITDA is in USD millions while Total Debt is in
    GBP millions, even when the 9M column is omitted from T4.4 so T4.4 has no own-period unit."""
    case = cs.MODEL_CASES["interim"]
    lines = case.handoffs["CP-1"].read_text(encoding="utf-8").splitlines()
    edited_lines = []
    in_t44 = False
    idx_9m = None
    for line in lines:
        if "T4.4" in line or "Income statement" in line:
            in_t44 = True
        elif in_t44 and line.startswith("###"):
            in_t44 = False
            idx_9m = None
        if in_t44 and line.startswith("|"):
            parts = [p.strip() for p in line.strip().strip("|").split("|")]
            if "9M 2025" in parts:
                idx_9m = parts.index("9M 2025")
                parts.pop(idx_9m)
            elif idx_9m is not None and len(parts) > idx_9m:
                parts.pop(idx_9m)
            if parts[0] == "EBITDA (Reported)":
                parts[-3] = "USD millions"
            line = "| " + " | ".join(parts) + " |"
        edited_lines.append(line)
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text("\n".join(edited_lines) + "\n", encoding="utf-8")
    built = cs.build_case(tmp_path / "run", replace(case, handoffs={"CP-1": cp1_path}))
    wb = Wb(snap.gather(snap.load_run(built.folder, built.stores.both())))
    cell = wb.cell("Credit metrics", "Total leverage", "9M 2025")
    assert cell.source.kind == "gap"
    assert (cell.value, cell.display) == (None, DASH)
    assert "different units" in (cell.source.written or "").casefold()
    assert "different units" in (cell.trace["written"] or cell.trace["reason"]).casefold()


def test_pro_forma_interest_cover_refuses_cross_currency_pro_forma_interest(tmp_path):
    """PF LTM Interest cover on Structuring EBITDA preserves Pro forma interest's Reporting unit
    and refuses when it differs from Structuring EBITDA's currency."""
    base_case = cs.MODEL_CASES["interim_adjusted"]
    cp1_text = (
        base_case.handoffs["CP-1"]
        .read_text(encoding="utf-8")
        .replace(
            "| 72.0 | 4.28 | 2025-12-31 | GBP millions |",
            "| 72.0 | 4.28 | 2025-12-31 | USD millions |",
        )
    )
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(cp1_text, encoding="utf-8")
    built = cs.build_case(
        tmp_path / "run",
        replace(
            base_case,
            handoffs={"CP-1": cp1_path, "CP-1D": base_case.handoffs["CP-1D"]},
        ),
    )
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    calc = json.loads(snapshot.model_files["calculation.json"])
    calc["history"]["columns"].append(
        {
            "id": "PF LTM",
            "kind": "LTM",
            "label": "PF LTM",
            "prior": None,
            "reason": None,
            "start": "2025-01-01",
            "end": "2025-12-31",
            "values": {"ebitda": {"amount": "340.0", "reason": None}},
        }
    )
    wb = Wb(
        replace(
            snapshot,
            model_files={**snapshot.model_files, "calculation.json": json.dumps(calc).encode()},
        )
    )
    cell = wb.cell("Credit metrics", "Interest cover on Structuring EBITDA", "PF LTM")
    assert cell.source.kind == "gap"
    assert (cell.value, cell.display) == (None, DASH)
    assert "different units" in (cell.source.written or "").casefold()
    assert "different units" in (cell.trace["written"] or cell.trace["reason"]).casefold()
