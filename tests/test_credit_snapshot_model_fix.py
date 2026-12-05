"""Keys for the C4 fix round (rulings RC32 to RC36, RC21d, RC2b, `.superpowers/sdd/credit-snapshot-
redesign/rulings-C.md`), from the C4 review's probes. SYNTHETIC cases (`credit_snapshot_case`
`CASES`, the retained TransDigm handoff as `tdg`, and three tiny inline handoffs); every expected
figure is worked by hand in `expected_workings.md` 13.10 and repeated in the comments here.
Geometry is by label through the `Sources` sheet, never by absolute address.
"""

from __future__ import annotations

import io
import json
import re
from collections import defaultdict
from dataclasses import replace

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

FIXTURES = cs.FIXTURES
UNIT_NOT_IN_HANDOFF = "unit not in handoff"


class Wb:
    """A workbook with its Model sheet and the Model rows of `Sources` by (block, row, column)."""

    def __init__(self, snapshot):
        self.book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
        self.ws = self.book["Model"]
        header, *rows = list(self.book["Sources"].values)
        self.sources = defaultdict(list)
        for values in rows:
            row = dict(zip(header, values, strict=True))
            if row["Sheet"] == "Model":
                self.sources[row["Block"], row["Row"], row["Column"]].append(row)

    def cell(self, block, row, column):
        found = self.sources.get((block, row, column), [])
        assert len(found) == 1, (
            f"Sources holds {len(found)} Model rows for {block} > {row} > {column}"
        )
        return self.ws[found[0]["Cell"]]

    @property
    def print_end(self):
        return int(re.findall(r"\$([0-9]+)", str(self.ws.print_area))[-1])

    def labels(self, after=0):
        return [
            (r[0].row, r[0].value)
            for r in self.ws.iter_rows(min_row=after + 1)
            if isinstance(r[0].value, str)
        ]

    def numbers(self):
        """Every number in a figure column of the Model grid."""
        return {
            float(c.value)
            for r in self.ws.iter_rows()
            for c in r[1:]
            if isinstance(c.value, int | float) and not isinstance(c.value, bool)
        }

    def strings(self):
        return {c.value for r in self.ws.iter_rows() for c in r if isinstance(c.value, str)}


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
    assert full.cell("Income statement", "Revenue", "FY2024").value == 1180.0
    assert full.cell("Income statement", "Revenue", "FY2025").value == 1234.5
    assert full.cell("Income statement", "Revenue YoY", "FY2025").value == pytest.approx(0.046186)
    assert full.cell("Income statement", "Gross profit margin", "FY2025").value == pytest.approx(
        0.54759
    )
    assert full.cell("Income statement", "Gross profit margin", "FY2024").value == "–"
    assert ("As reported", "Revenue", "FY2025") not in full.sources
    assert ("As reported", "Revenues, net", "FY2025") in full.sources  # no synonym is merged in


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
    """RC33 (amends RC6): below the print area, one row per instrument, one column per attribute the
    handoff writes. `full`: carrying values 588.0, 349.1, 495.0 and 80.0, reporting-currency amounts
    472.5, 350.0, 430.0 and 80.0, FX rates 0.7875, 1.0 and 0.86, spreads 375, 250 and 175, floor 50,
    amortisation 6.0, commitment 150.0 and 100.0 (each as the table writes it). TransDigm: the
    650 commitment of the securitisation facility and the `Financing cost adjustment` -188 among
    them. A figure is under the column header that names its attribute."""
    book = full if case == "full" else tdg
    expected = instrument_figures(path)
    assert len(expected) > 10
    end = book.print_end
    headers = defaultdict(set)
    for row in book.ws.iter_rows(min_row=end + 1):
        for c in row:
            if isinstance(c.value, str):
                attr = next(
                    (a for a in ATTRIBUTES if c.value == a or c.value.startswith(f"{a} (")),
                    None,
                )
                if attr is not None:
                    headers[attr].add(c.column)
    missing = []
    for (instrument, attribute), number in expected.items():
        found = any(
            isinstance(c.value, int | float)
            and float(c.value) == number
            and c.column in headers[attribute]
            for row in book.ws.iter_rows(min_row=end + 1)
            if isinstance(row[0].value, str) and row[0].value.startswith(instrument)
            for c in row[1:]
        )
        if not found:
            missing.append((instrument, attribute, number))
    assert missing == []


# --- RC21d: a stated gap is drawn as its text -----------------------------------------------------

NOT_CALCULABLE = "Not calculable: no FY2024 cash interest"


def resolved(book, value, depth=0):
    match = (
        re.fullmatch(r"=\s*'?([A-Za-z ]+)'?!\$?([A-Z]+)\$?([0-9]+)", value)
        if isinstance(value, str)
        else None
    )
    if match and depth < 5:
        return resolved(book, book[match[1]][f"{match[2]}{match[3]}"].value, depth + 1)
    return value


# RC1, RC37: As reported Sources rows keep the column as written; the grid header is compact (RC36)
WRITTEN_FY2024 = "FY2024 / 2024-12-31"


def test_a_register_gap_written_as_text_is_drawn_as_that_text_on_the_model_and_the_snapshot(full):
    """RC21d, case `full`: the register's FY2024 `EBITDA / cash interest` and `Adjusted EBITDA /
    cash interest` are `Not calculable: no FY2024 cash interest`. RD40, RD47c: the Model's As
    reported cell is drawn as a gap, `–`, and its comment is that text exactly (its Sources row
    keeps the text, kind copied). The Snapshot no longer draws it: the Totals block and the
    Financials rows are gone (CS-R10 `gather_only` home Model, RD14 `model_only`), so the base's
    four mirrors have no Snapshot cell and the text lives on the Model alone (key fix 11)."""
    sheet = full.book["Snapshot"]
    shown = [
        c.coordinate
        for row in sheet.iter_rows()
        for c in row
        if resolved(full.book, c.value) == NOT_CALCULABLE
    ]
    assert shown == [], shown
    for label in ("EBITDA / cash interest", "Adjusted EBITDA / cash interest"):
        cell = full.cell("As reported", label, WRITTEN_FY2024)
        assert cell.value == "–", (label, cell.value)
        assert cell.comment is not None and cell.comment.text == NOT_CALCULABLE, label
        (source,) = full.sources["As reported", label, WRITTEN_FY2024]
        assert (source["Kind"], source["Handoff text"]) == ("copied", NOT_CALCULABLE), source


# --- RC39: the Net debt table's repeated measures -------------------------------------------------


def snapshot_source(book, block, row, column):
    """The one Snapshot Sources row of (block, row, column)."""
    header, *rows = list(book["Sources"].values)
    found = [
        dict(zip(header, r, strict=True))
        for r in rows
        if r[0] == "Snapshot" and (r[3], r[4], r[5]) == (block, row, column)
    ]
    assert len(found) == 1, found
    return found[0]


def test_the_net_debt_tables_gross_debt_is_not_drawn_again_and_the_snapshot_links_total_debt(full):
    """RC39, 13.3 item 20, case `full`: Net debt data `Gross debt` FY2025 1,450.0 equals T4.6 `Total
    Debt` FY2025 1,450.0, so As reported holds no `Gross debt` row and the Snapshot's Financials
    `Gross debt` FY2025 mirrored the Balance sheet `Total debt` FY2025 cell. Key fix 11 (CS-R9,
    RD14: the Financials `Gross debt` row is no longer drawn): the Snapshot's `Balance sheet and
    credit metrics` `Total debt` FY2025 is that mirror."""
    assert not [key for key in full.sources if key[:2] == ("As reported", "Gross debt")]
    total = full.sources["Balance sheet", "Total debt", "FY2025"][0]["Cell"]
    mirror = snapshot_source(full.book, "Balance sheet and credit metrics", "Total debt", "FY2025")
    assert full.book["Snapshot"][mirror["Cell"]].value == f"=Model!${total[0]}${total[1:]}"
    assert full.ws[total].value == 1450.0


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
    assert book.cell("Balance sheet", "Total debt", "FY2025").value == 1450.0
    assert book.cell("As reported", "Gross debt", "FY2025 / 2025-12-31").value == 1500.0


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
    reported with its own `USD millions` Unit row; (2) the Snapshot's Financials mirror of it no
    longer exists (CS-R9, RD14), so the Snapshot's `Balance sheet and credit metrics` row for the
    GBP twin mirrors the GBP Balance sheet cell and no Snapshot cell mirrors the USD one (key fix
    11)."""
    book = of_handoffs(CP_1=net_debt_clash(NET_DEBT_USD))
    column = "FY2025 / 2025-12-31"
    kept = book.sources.get(("As reported", measure, column), [])
    assert len(kept) == 1, "the USD figure is dropped from the Model"
    assert book.ws[kept[0]["Cell"]].value == digits
    (unit,) = book.sources["As reported", measure, "Unit"]
    assert unit["Handoff text"] == "USD millions"
    gbp = book.sources["Balance sheet", twin, "FY2025"][0]["Cell"]
    assert book.ws[gbp].value == digits  # the GBP figure is a different one with equal digits
    mirror = snapshot_source(book.book, "Balance sheet and credit metrics", twin, "FY2025")
    formula = book.book["Snapshot"][mirror["Cell"]].value
    assert formula == f"=Model!${gbp[0]}${gbp[1:]}", "the GBP row mirrors the GBP cell"
    usd = f"=Model!${kept[0]['Cell'][0]}${kept[0]['Cell'][1:]}"
    assert not [
        c.coordinate for row in book.book["Snapshot"].iter_rows() for c in row if c.value == usd
    ], "a Snapshot cell mirrors the USD figure"


# --- RC40: computed ratio display formats ---------------------------------------------------------

PERCENT = "0.0%;(0.0%)"
MULTIPLE = '0.00"x";(0.00"x")'
DAYS = "0;(0)"
PERCENT_ROW = re.compile(r"YoY$|margin$| to revenue$|^FCF to debt$|^Cash tax rate$")
MULTIPLE_ROW = re.compile(r"leverage|^Interest cover|multiple$|^Total-debt Multiple$")
DAYS_ROW = re.compile(r"^(DSO|DSI|DPO)$")


def ruled_format(row):
    """RC40: the display format a computed Model cell of this row label takes, else None."""
    for pattern, shown in ((PERCENT_ROW, PERCENT), (MULTIPLE_ROW, MULTIPLE), (DAYS_ROW, DAYS)):
        if pattern.search(row):
            return shown
    return None


def model_cases(tmp_path):
    interim = cs.build_case(tmp_path / "interim", cs.MODEL_CASES["interim"])
    yield "interim", Wb(snap.gather(snap.load_run(interim.folder, interim.stores.both())))
    yield "tdg_cp1", of_case("full", tmp_path / "tdg", cs.TDG_CP1)


def test_computed_ratios_show_as_percent_multiple_and_days_with_the_values_unchanged(tmp_path):
    """RC40 (owner D71): display only. A computed percent quantity reads `0.0%;(0.0%)`, a multiple
    `0.00"x";(0.00"x")`, a day count `0;(0)`, on the Model and on the Snapshot mirror of it. The
    stored value is not rescaled: interim Gross profit margin Q1 2024 stays a fraction below 1. A
    written Total leverage or Interest cover figure takes its row's ratio format too (RD28, RD34a:
    written or computed; the value is unchanged)."""
    checked = 0
    for name, book in model_cases(tmp_path):
        ruled = {}
        for (block, row, _), rows in book.sources.items():
            for found in rows:
                cell = book.ws[found["Cell"]]
                if not isinstance(cell.value, int | float) or isinstance(cell.value, bool):
                    continue
                if found["Kind"] == "computed" and ruled_format(row):
                    assert cell.number_format == ruled_format(row), (name, block, row, cell.value)
                    ruled[found["Cell"]] = cell.number_format
                    checked += 1
                elif found["Kind"] == "copied" and row in ("Total leverage", "Interest cover"):
                    assert cell.number_format == MULTIPLE, (name, block, row)  # RD28, RD34a
        assert ruled, name
        for row in book.book["Snapshot"].iter_rows():
            for cell in row:
                found = re.fullmatch(r"=Model!\$?([A-Z]+)\$?([0-9]+)", str(cell.value))
                if found and found[1] + found[2] in ruled:
                    assert cell.number_format == ruled[found[1] + found[2]], (name, cell.coordinate)
        if name == "interim":
            margin = book.cell("Income statement", "Gross profit margin", "Q1 2024")
            assert 0 < margin.value < 1  # stored as a fraction, shown as a percent
    assert checked > 100


# --- RC41: growth declines in red -----------------------------------------------------------------


def test_every_model_growth_cell_shows_a_decline_in_red_and_never_green(tmp_path):
    """RC41 (owner, 2026-12-03): a Model YoY cell (Revenue, segment, Gross profit, Adj. EBITDA) or a
    revenue-growth driver cell carries a font-colour-only conditional rule, the `1M move` pattern:
    `AND(ISNUMBER(<cell>),<cell><0)` in `DC2626`. No rule colours the cell green, and the RC40
    format and the value are as before (YoY `0.0%;(0.0%)`)."""
    covered = 0
    for name, book in model_cases(tmp_path):
        growth = [
            (found["Cell"], row)
            for (block, row, _), rows in book.sources.items()
            for found in rows
            if found["Kind"] in ("computed", "copied")
            and (row.endswith("YoY") or (block == "Assumptions" and row == "Revenue growth"))
            and isinstance(book.ws[found["Cell"]].value, int | float)
        ]
        assert growth, name
        for cell, row in growth:
            rules = [
                rule
                for entry in book.ws.conditional_formatting
                if cell in entry.sqref
                for rule in entry.rules
            ]
            red = [r for r in rules if r.formula == [f"AND(ISNUMBER({cell}),{cell}<0)"]]
            assert len(red) == 1, (name, row, cell, "no decline rule")
            assert red[0].dxf.font.color.rgb[-6:] == "DC2626", (name, row, cell)
            assert red[0].dxf.fill is None, (name, row, cell)
            greens = [
                r
                for r in rules
                if r.dxf is not None
                and r.dxf.font is not None
                and r.dxf.font.color is not None
                and str(r.dxf.font.color.rgb)[-6:] == "15803D"
            ]
            assert not greens, (name, row, cell, "coloured green")
            if row.endswith("YoY"):
                assert book.ws[cell].number_format == PERCENT, (name, row, cell)
            covered += 1
    assert covered > 20


# --- RC2b: a currency that differs from the corner ------------------------------------------------


def test_a_facility_in_another_currency_than_the_corner_carries_its_currency_in_its_label(full):
    """RC2b, case `full` (corner `GBP millions`): Term Loan B is USD and the 2032 notes EUR, so
    their rows read `Term Loan B (USD m)` and `6.25% Senior Notes 2032 (EUR m)`; the GBP rows keep
    their names."""
    labels = {
        row: full.cell("Balance sheet", row, "Row label").value
        for (block, row, column) in full.sources
        if block == "Balance sheet" and column == "Row label"
    }
    named = {
        name: value
        for name, value in labels.items()
        if name.startswith(("Term Loan B", "6.25%", "4.50%", "Revolving"))
    }
    assert sorted(named.values()) == sorted(
        [
            "Term Loan B (USD m)",
            "6.25% Senior Notes 2032 (EUR m)",
            "4.50% Senior Notes 2030",
            "Revolving Credit Facility",
        ]
    )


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
    30, -5, 145) are each a number in the Model grid, found by column name under As reported."""
    book = of_handoffs(CP_1=NO_STATEMENTS, CP_1D=NO_STATEMENTS_1D)
    assert {100.0, 20.0, 30.0, -5.0, 145.0} <= book.numbers()


def test_an_unperioded_instrument_table_keeps_its_principals_on_the_model():
    """RC35 (H1): a T4.18 table with no period register (Alpha 111, Beta 222): both principals are
    numbers in the Model grid."""
    table = (
        "# Northbridge\n### T4.18 Debt facilities\n\n| Rank | Instrument | Principal |\n"
        "|---|---|---|\n"
        "| Senior | Alpha | 111 |\n| Senior | Beta | 222 |\n"
    )
    assert {111.0, 222.0} <= of_handoffs(CP_1=table).numbers()


def test_absent_model_tables_draw_their_own_head_with_the_gap_line_directly_below(full):
    """RC35 (M2), CS-R2, RD23, RD41, RD41a: `full` has no T4.10, T4.16 or T4.17 register; each
    absent Model table draws its own section head (`Segment data`, `Operating KPIs`, `EBITDA
    adjustments`) with `Not available for this run.` directly below it, outside the present Income
    statement block (nothing under Structuring EBITDA); the reason (the register missing) is a
    `Reason` row on Sources."""
    lines = [
        found["Cell"]
        for rows in full.sources.values()
        for found in rows
        if found["Kind"] == "gap" and found["Column"] in ("Text", "Bridge")
    ]
    assert len(lines) == 3, lines
    heads = []
    for cell in lines:
        assert full.ws[cell].value == "Not available for this run.", cell
        above = full.ws.cell(row=full.ws[cell].row - 1, column=full.ws[cell].column).value
        heads.append(above)
    assert sorted(heads, key=str) == ["EBITDA adjustments", "Operating KPIs", "Segment data"], heads
    book = full.book["Sources"]
    head = [c.value for c in book[1]]
    reasons = [
        dict(zip(head, (c.value for c in row), strict=True))["Handoff text"]
        for row in book.iter_rows(min_row=2)
        if row[head.index("Column")].value == "Reason"
    ]
    for register in ("T4.10", "T4.16", "T4.17"):
        assert [r for r in reasons if isinstance(r, str) and register in r], register


def test_tdg_rows_carry_no_unit_suffix_when_the_units_are_one_unit_and_none_is_a_gap_reason(tdg):
    """RC35 (M3), RC24: the TransDigm statements say `USD millions` and the Net debt table `US$m`,
    one unit: Adj. EBITDA (income statement and cash flow) and Net debt are drawn with no
    `(US$m)` suffix."""
    assert tdg.cell("Income statement", "Adj. EBITDA", "Row label").value == "Adj. EBITDA"
    assert tdg.cell("Cash flow", "Adj. EBITDA", "Row label").value == "Adj. EBITDA"
    assert tdg.cell("Balance sheet", "Net debt", "Row label").value == "Net debt"


def test_a_gap_reason_is_never_drawn_as_a_unit(tmp_path):
    """RC35 (M3): in `no_scorecard` Net debt reads `Net debt (unit not in handoff)` today; no row
    label may carry a gap reason as its unit."""
    book = of_case("no_scorecard", tmp_path)
    assert [v for _, v in book.labels() if UNIT_NOT_IN_HANDOFF in v] == []


def test_no_tdg_row_is_drawn_twice(tdg):
    """RC35 (L4): a row that shares both its folded label and its figures with another is drawn
    twice. The retained handoff has two such pairs by design (the same caption in the income and
    cash-flow statements: refinancing costs and net income); `Cash` is not one of them."""
    seen = defaultdict(list)
    for row in tdg.ws.iter_rows():
        if isinstance(row[0].value, str):
            figures = tuple(c.value for c in row[1:] if isinstance(c.value, int | float))
            if figures:
                seen[re.sub(r"\s+", " ", row[0].value.casefold()).strip(), figures].append(
                    row[0].row
                )
    assert sorted(label for (label, _), rows in seen.items() if len(rows) > 1) == [
        "net income",
        "refinancing costs",
    ]


# Key fix 11 (RD14, CS-R9, CS-R10, CS-R15, RD23): the base Snapshot's cells moved with PR D, so the
# frozen file is compared by value, not by address. A base value must be shown somewhere on the
# reader sheets (Snapshot, Model, Inputs, Matrix), or be one of these, each by its ruling.
# Data the Snapshot no longer draws and Sources keeps (the value must be on a Sources row):
BASE_DATA_ON_SOURCES = {
    # RD23: a cell gap shows `–`, its reason is on Sources
    *("needs add-back ids in the bridge", "not in handoff", "no peers named"),
    *("Strengths and weaknesses are not in this run.", "The credit scorecard is not in this run."),
    # CS-R10 (not drawn, kept on a Sources context row): status, why it matters, credit impact,
    # the rating dates
    *("Expected", "Pending", "Signals a debt-funded step up in borrowing."),
    *("Leaves the 2027 term loan unrefinanced.", "2026-03-10", "2026-03-12"),
}
# Dropped by ruling, not kept on Sources: CS-R10 draws a shareholder as `Owner / class: Economic
# interest` and nothing else (the credit-relevance sentence is not drawn); RC35 M3 never draws a
# gap reason as a unit, so `unit not in handoff` has no cell.
BASE_TEXT_DROPPED = {
    "The sponsor can direct financial policy.",
    "The free float limits the sponsor's room to add debt.",
    "unit not in handoff",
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
# level `Not scored` keeps its reason as the comment, RD44, and is pinned in the layout key)
BASE_MARKER = re.compile(
    r"^(Not supplied|Not applicable|Not calculable)|^(–|n\.a\.)$|source dash", re.IGNORECASE
)  # RD50(i): case-insensitive; delivery's `not applicable` is a marker too (RD51(a))


def gap_marker_kept(book, value, dash_comments, header, rows) -> bool | None:
    """RD40, RD47c, RD44: None when the frozen base value is no gap marker. A marker the base drew
    as the face is now `–` with the base text, exactly, as that cell's comment (the frozen base is
    not edited); a level `Not scored` is a `–` cell whose copied Sources row keeps the text."""
    if not isinstance(value, str):
        return None
    if BASE_MARKER.search(value):
        return value in dash_comments
    if value == "Not scored":
        held = [
            book[r[0]][r[1]]
            for r in rows
            if r[2] == "copied" and r[header.index("Handoff text")] == value
        ]
        return any(c.value == "–" and c.comment is not None for c in held)
    return None


@pytest.mark.parametrize("name", ["no_scorecard", "full"])
def test_the_snapshot_sheet_shows_what_the_base_showed(name, tmp_path):
    """RC35 (L1), key fix 11: every value of the base commit d27292996's Snapshot, frozen in
    `base_snapshot_values_<case>.json` (built from that commit's writer), is still shown on a reader
    sheet (a `=Model!` mirror resolved; the new home of a moved cell is the Snapshot mirror, the
    Model, `Inputs` or `Matrix`), or is a reason or a not-drawn value kept on Sources, or a label
    the redesign renamed or dropped (the two sets above, each by its ruling). A formula string of
    the base names base addresses, so it is exempt (the formulas key pins formulas)."""
    book = of_case(name, tmp_path).book
    frozen = json.loads((FIXTURES / f"base_snapshot_values_{name}.json").read_text("utf-8"))
    shown, text, dash_comments = set(), [], set()
    for sheet in ("Snapshot", "Model", "Inputs", "Matrix"):
        for row in book[sheet].iter_rows():
            for c in row:
                if c.value is not None:
                    value = resolved(book, c.value)
                    shown.add(value)
                    if isinstance(value, str):
                        text.append(value)
                    if value == "–" and c.comment is not None:
                        dash_comments.add(c.comment.text)  # RD40: a marker's text is the comment
    blob = "\n".join(text)
    header, *rows = list(book["Sources"].values)
    kept = "\n".join(str(r[header.index("Handoff text")]) for r in rows)
    lost = []
    for coordinate, value in frozen.items():
        if isinstance(value, str) and value.startswith("FORMULA "):
            continue
        marked = gap_marker_kept(book, value, dash_comments, header, rows)
        if marked is not None:
            lost += [] if marked else [(coordinate, value)]
            continue
        if value in shown or (isinstance(value, str) and value in blob):
            continue
        if value in BASE_DATA_ON_SOURCES and value in kept:
            continue
        if value in BASE_LABELS_REDRAWN or value in BASE_TEXT_DROPPED:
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
    for rows in book.sources.values():
        for row in rows:
            cell = book.ws[row["Cell"]]
            if row["Block"] != "Header" and cell.value in (18, 20, 30) and row["Line"]:
                traces[cell.value] = (row["Line"], row["Cell"])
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
    """RC36: the compact label of `FY2025 / 2025-12-31` is `FY2025` (the 2026-11-30 display ruling);
    the header cell's Sources row keeps the written label with its dates. TransDigm's fiscal years
    end 2023-09-30, 2024-09-30 and (the forecast base) none printed for FY2025 beyond the
    statements: its first two are checked against their printed ends."""
    book = full if case == "full" else tdg
    header = [c.value for c in book.ws[3][1:] if isinstance(c.value, str)]
    assert (
        header[: len(labels) if case == "full" else 2]
        == labels[: len(labels) if case == "full" else 2]
    )
    ends = {
        "full": {"FY2024": "2024-12-31", "FY2025": "2025-12-31"},
        "tdg": {"FY2023": "2023-09-30", "FY2024": "2024-09-30"},
    }[case]
    for label, end in ends.items():
        text = [
            f"{row['Column']} {row['Handoff text']}"
            for rows in book.sources.values()
            for row in rows
            if row["Block"] == "Header" and row["Row"] == "Period"
        ]
        assert any(label in t and end in t for t in text), (label, end)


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
    (row,) = wb.sources["Credit metrics", "Total leverage", "9M 2025"]
    assert row["Kind"] == "gap"
    cell = wb.ws[row["Cell"]]
    assert cell.value == "–"
    assert cell.comment is not None and "different units" in cell.comment.text.casefold()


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
    (row,) = wb.sources["Credit metrics", "Interest cover on Structuring EBITDA", "PF LTM"]
    assert row["Kind"] == "gap"
    cell = wb.ws[row["Cell"]]
    assert cell.value == "–"
    assert cell.comment is not None and "different units" in cell.comment.text.casefold()
