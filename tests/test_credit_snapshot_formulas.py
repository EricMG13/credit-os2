"""The Credit Snapshot workbook's formulas, dropdowns and constants.

No spreadsheet program is run (owner, 2026-11-26): each kind of formula is pinned by the exact text
the writer ships in one named cell for a known row, so a reviewer can evaluate that text by hand;
the rest are structural facts (every function is one Excel knows, every name is a cell the file
holds, no cached value, the lists the dropdowns offer).

The Northbridge Holdings plc cases are synthetic (2026-03-31). The TransDigm scope uses retained
2024-09-30 CP-1 only.
"""

from __future__ import annotations

import io
import re
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook
from openpyxl.utils import FORMULAE, column_index_from_string
from test_credit_snapshot_fidelity import RULES
from test_credit_snapshot_workbook import cell_of, listed, sources

from deploy_vii.context import load_context
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_formulas as fx
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow import recommendation as rec
from deploy_workflow import reference_portfolios as rp

pytestmark = pytest.mark.slow

READER_SHEETS = ("Snapshot", "Model", "Inputs", "Matrix")
CLO, LVLN = "CLO portfolio", "Loan index fund (LVLN)"


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    built = cs.build_case(tmp_path_factory.mktemp("full"), cs.CASES["full"])
    return snap.gather(snap.load_run(built.folder, built.stores.both()))


@pytest.fixture(scope="module")
def raw(full):
    return writer.workbook_bytes(full)


@pytest.fixture(scope="module")
def book(raw):
    return load_workbook(io.BytesIO(raw))


@pytest.fixture(scope="module", params=("no_scorecard", "tdg_cp1"))
def bare(request, tmp_path_factory):
    built = cs.build_case(tmp_path_factory.mktemp(request.param), cs.CASES[request.param])
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    return load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))


def formulas(book) -> list[tuple[str, str, str]]:
    return [
        (name, cell.coordinate, cell.value)
        for name in READER_SHEETS
        for row in book[name].iter_rows()
        for cell in row
        if cell.data_type == "f"
    ]


def text_of(book, sheet, block, row, column):
    return cell_of(book, block=block, row=row, column=column, sheet=sheet).value


# --- Structure ------------------------------------------------------------------------------------


def test_every_function_a_formula_uses_is_one_openpyxl_knows(book, bare):
    used = {name for _, _, text in formulas(book) for name in re.findall(r"([A-Z]+)\(", text)}
    assert {"IF", "INDEX", "COUNTIF", "ROUND", "INT", "MIN", "N"} <= used
    for opened in (book, bare):
        found = set()
        for _, _, text in formulas(opened):
            found |= set(re.findall(r"([A-Z][A-Z0-9.]*)\(", re.sub(r'"[^"]*"', "", text)))
        assert found and found <= set(FORMULAE), found - set(FORMULAE)


def test_every_formula_is_a_formula_cell_with_a_formula_row_on_sources_and_no_value(raw, book):
    rows = {(r["Sheet"], r["Cell"]): r for r in sources(book) if r["Kind"] == "formula"}
    cells = {(sheet, cell) for sheet, cell, _ in formulas(book)}
    assert cells == set(rows) and len(cells) > 100
    for sheet, cell, text in formulas(book):
        assert rows[sheet, cell]["Handoff text"] == text
    cached = load_workbook(io.BytesIO(raw), data_only=True)
    assert all(cached[sheet][cell].value is None for sheet, cell in cells)


REFERENCE = re.compile(r"(?:([A-Za-z]+)!)?(\$?[A-Z]{1,3}\$?[0-9]+)(?::(\$?[A-Z]{1,3}\$?[0-9]+))?")


def joined_blank(sheet, cell, copied) -> bool:
    """A blank identifier cell the writer left on purpose: unfilled, empty, under an Inputs `FIGI`
    or `Bloomberg ID` header, with no Sources row of its own, and beside the other identifier of
    the same instrument, which is a copied cell (the instrument was joined; owner's rule)."""
    above = [c.value for c in sheet[cell.column_letter][: cell.row]]
    heads = [h for h in above if h in ("FIGI", "Bloomberg ID")]
    if cell.fill.fill_type is not None or not heads:
        return False
    step = 1 if heads[-1] == "FIGI" else -1
    twin = sheet.cell(row=cell.row, column=cell.column + step)
    return twin.value not in (None, "") and (sheet.title, twin.coordinate) in copied


def test_every_name_in_a_formula_is_a_cell_the_file_holds(book, bare):
    for opened in (book, bare):
        analyst = {(r["Sheet"], r["Cell"]) for r in sources(opened) if r["Kind"] == "analyst"}
        copied = {(r["Sheet"], r["Cell"]) for r in sources(opened) if r["Kind"] == "copied"}
        for sheet, address, text in formulas(opened):
            for found in REFERENCE.finditer(re.sub(r'"[^"]*"', "", text)):
                named, first, last = found.groups()
                assert named in READER_SHEETS, (sheet, address, text)
                for end in (first, last):
                    if end is None:
                        continue
                    plain = end.replace("$", "")
                    letters = re.match(r"[A-Z]+", plain).group()
                    number = int(plain[len(letters) :])
                    target = opened[named]
                    assert number <= target.max_row, (sheet, address, end)
                    assert column_index_from_string(letters) <= target.max_column
                if last is None:
                    held = target[first.replace("$", "")]
                    assert (
                        held.value not in (None, "")
                        or (named, held.coordinate) in analyst
                        or joined_blank(target, held, copied)
                    ), (
                        sheet,
                        address,
                        first,
                    )


def test_only_a_joined_instruments_blank_identifier_may_be_named_empty(book):
    sheet = book["Inputs"]
    copied = {(r["Sheet"], r["Cell"]) for r in sources(book) if r["Kind"] == "copied"}
    figi = next(c for row in sheet.iter_rows() for c in row if c.value == "FIGI")
    rows = [sheet.cell(row=figi.row + n, column=figi.column) for n in range(1, 6)]
    blank = [c for c in rows if joined_blank(sheet, c, copied)]
    assert [c.row for c in blank] == [figi.row + 1]  # Term Loan B only
    empty_row = sheet.cell(row=figi.row + 6, column=figi.column)  # one row past the table
    assert empty_row.value in (None, "") and not joined_blank(sheet, empty_row, copied)


def test_a_name_the_workbook_does_not_hold_is_refused_loudly():
    one = fx.At("Matrix", "Nothing", "Row", "Column")
    with pytest.raises(ValueError, match="does not hold"):
        fx.resolve(fx.Formula("=⟦0⟧", (one,)), {})


def test_a_table_lookup_must_be_laid_out_as_the_grid_it_reads():
    cells = tuple(fx.At("Matrix", "T", f"r{i}", "c") for i in range(4))
    where = {("Matrix", "T", f"r{i}", "c"): f"B{i + 1}" for i in range(4)}
    flat = fx.Formula("=SUM(⟦0⟧)", (fx.Span(cells, (2, 2)),))
    with pytest.raises(ValueError, match="grid"):
        fx.resolve(flat, where)
    assert fx.resolve(fx.Formula("=SUM(⟦0⟧)", (fx.Span(cells),)), where) == (
        "=SUM(Matrix!$B$1:$B$4)"
    )


# --- The methodology's constants ------------------------------------------------------------------


def test_the_matrix_holds_each_methodology_constant_once_as_a_rule_cell(book):
    """The key's own `test_every_methodology_constant_is_one_rule_row_on_matrix` compares
    `Counter(RULES)`, which counts each constant by its VALUE (a Counter built from a dict), so it
    cannot pass for any writer; this is the comparison it means."""
    rows = [r for r in sources(book) if r["Kind"] == "rule"]
    assert {r["Sheet"] for r in rows} == {"Matrix"}
    keys = [(r["Block"], r["Row"], r["Column"]) for r in rows]
    assert sorted(keys) == sorted(RULES) and len(set(keys)) == len(keys)
    for row in rows:
        want = RULES[row["Block"], row["Row"], row["Column"]]
        got = book["Matrix"][row["Cell"]].value
        assert got == want and isinstance(got, int | str)
        assert isinstance(got, int) == isinstance(want, int)


def test_the_formulas_read_the_constants_from_those_cells(book):
    def cell(block, row, column):
        return cell_of(book, block=block, row=row, column=column, sheet="Matrix").coordinate

    result = text_of(book, "Matrix", "Result", "Term Loan B", CLO)
    assert "Matrix!$B$55:$F$59" in result
    assert f"Matrix!${cell('Credit Score rules', 'Cap level', 'Value')[0]}$" in result
    edges = text_of(book, "Matrix", "Valuation", "Term Loan B", LVLN)
    for name in ("Score 1 edge", "Score 2 edge", "Score 4 edge", "Score 5 edge"):
        address = cell("Valuation bands", name, "Difference (bp)")
        assert f"Matrix!${address[0]}${address[1:]}" in edges
    score = text_of(book, "Inputs", "Credit Score from factors", "Credit Score", "Value")
    for name in ("Minimum scored factors", "Floor level"):
        address = cell("Credit Score rules", name, "Value")
        assert f"Matrix!${address[0]}${address[1:]}" in score


# --- Each kind of formula, as written -------------------------------------------------------------


def joined(*parts: str) -> str:
    return "".join(parts)


def ref(book, sheet, block, row, column) -> str:
    """`Sheet!$C$60` for the one figure or analyst cell the Sources sheet files under that name
    (the layout may move a block; the key never names an absolute address)."""
    found = [
        r
        for r in sources(book)
        if (r["Sheet"], r["Block"], r["Row"], r["Column"]) == (sheet, block, row, column)
        and r["Kind"] not in ("label", "context")
    ]
    assert len(found) == 1, (sheet, block, row, column, found)
    match = re.fullmatch(r"([A-Z]+)([0-9]+)", found[0]["Cell"])
    return f"{sheet}!${match[1]}${match[2]}"


def span(first: str, last: str) -> str:
    """`Snapshot!$A$34:$Q$34` from two `ref`s."""
    return f"{first}:{last.split('!')[1]}"


def model_ref(book, block, row, column) -> str:
    return ref(book, "Model", block, row, column)


def enterprise_value_text(book) -> str:
    """CS-R15, RD3: the enterprise-value formula as it was, reading the analyst's inputs on `Inputs`
    and the Model's own Net debt and EBITDA cells (same measure and period) by `=Model!$col$row`.
    Written from the text pinned before PR D; only the addresses changed."""
    equity, multiple, period, currency = (
        ref(book, "Inputs", "Equity value", row, "Value")
        for row in ("Equity value", "EV multiple", "EV period", "EV currency")
    )
    debt = {
        year: model_ref(book, "Balance sheet", "Net debt", f"{year} / {year[2:]}-12-31")
        for year in ("FY2025", "FY2024")
    }
    ebitda = {y: model_ref(book, "Income statement", "EBITDA", y) for y in ("FY2025", "FY2024")}
    return joined(
        f'=IF({period}="","",IF(ISNUMBER({equity}),IF({period}="FY2025",',
        f'IF(AND(ISNUMBER({debt["FY2025"]}),{currency}="GBP"),{equity}+{debt["FY2025"]},""),',
        f'IF({period}="FY2024",',
        f'IF(AND(ISNUMBER({debt["FY2024"]}),{currency}="GBP"),{equity}+{debt["FY2024"]},""),"")),',
        f'IF(ISNUMBER({multiple}),IF({period}="FY2025",',
        f'IF(AND(ISNUMBER({ebitda["FY2025"]}),{currency}="GBP"),{multiple}*{ebitda["FY2025"]},""),',
        f'IF({period}="FY2024",',
        f'IF(AND(ISNUMBER({ebitda["FY2024"]}),{currency}="GBP"),{multiple}*{ebitda["FY2024"]},""),"")),"")))',
    )


def rec_ref(book, column) -> str:
    return ref(book, "Snapshot", "Recommendation", "CLO portfolio", column)


def cap_ref(book, column) -> str:
    return ref(book, "Snapshot", "Capital structure", "Term Loan B", column)


def score_text(book) -> str:
    """The Credit Score formula over the scorecard strip (17 factor cells in one row, Scale first,
    Financial policy last); Liquidity and Maturity profile are the two the floor rule reads."""

    def factor(name: str) -> str:
        return ref(book, "Snapshot", "Scorecard", name, "Level")

    strip = span(factor("Scale"), factor("Financial policy"))
    liquidity, maturity = factor("Liquidity"), factor("Maturity profile")
    return joined(
        f'=IF(COUNT({strip})<Matrix!$G$72,"",',
        f"MAX(INT((2*SUM({strip})+COUNT({strip}))/(2*COUNT({strip}))),",
        f"IF(OR({liquidity}=5,{maturity}=5),Matrix!$G$73,0)))",
    )


PINNED = [
    (
        ("Inputs", "Credit Score from factors", "Credit Score", "Value"),
        lambda book: score_text(book),
    ),
    (
        ("Matrix", "Eligible", "Term Loan B", "CLO portfolio"),
        '=IF(Inputs!$B$11="","",IF(COUNTIF(Matrix!$K$73,Inputs!$B$11)>0,1,0))',
    ),
    (
        ("Matrix", "Median (bp)", "Term Loan B", "Loan index fund (LVLN)"),
        joined(
            '=IF(Matrix!$C$86<>1,"",IF(OR(Inputs!$C$11="",NOT(OR(Inputs!$L$7="percent",',
            'Inputs!$L$7="basis points"))),"",IF(N(IF(AND(Inputs!$B$11="loan",',
            'Inputs!$C$11="BB"),Matrix!$D$16,IF(AND(Inputs!$B$11="loan",Inputs!$C$11="B"),',
            'Matrix!$D$17,"")))>=5,IF(AND(Inputs!$B$11="loan",Inputs!$C$11="BB"),',
            'Matrix!$C$16,IF(AND(Inputs!$B$11="loan",Inputs!$C$11="B"),Matrix!$C$17,',
            '""))*IF(Inputs!$L$7="percent",100,1),"")))',
        ),
    ),
    (
        ("Matrix", "Difference (bp)", "Term Loan B", "Loan index fund (LVLN)"),
        joined(
            '=IF(OR(Matrix!$K$86="",NOT(ISNUMBER(Inputs!$D$11)),',
            'NOT(ISNUMBER(Inputs!$E$11))),"",ROUND(Inputs!$D$11-Matrix!$K$86,6))',
        ),
    ),
    (
        ("Matrix", "Valuation", "Term Loan B", "Loan index fund (LVLN)"),
        joined(
            '=IF(Matrix!$E$94="","",IF(Matrix!$E$94>=Matrix!$C$73,1,',
            "IF(Matrix!$E$94>Matrix!$C$74,2,IF(Matrix!$E$94>=Matrix!$C$75,3,",
            "IF(Matrix!$E$94>Matrix!$C$76,4,5)))))",
        ),
    ),
    (
        ("Matrix", "Limit breach", "Term Loan B", "CLO portfolio"),
        joined(
            '=IF(Matrix!$B$86<>1,"",IF(OR(COUNTA(Matrix!$G$21)>0,',
            '(Inputs!$C$11="IG")*COUNTIF(Matrix!$C$26:$C$27,',
            '"breached")+(Inputs!$C$11="BB")*COUNTIF(Matrix!$E$26:$E$27,',
            '"breached")+(Inputs!$C$11="B")*COUNTIF(Matrix!$G$26:$G$27,',
            '"breached")+(Inputs!$C$11="CCC")*COUNTIF(Matrix!$I$26:$I$27,',
            '"breached")+(Inputs!$C$11="Unrated")*COUNTIF(Matrix!$K$26:$K$27,"breached")>0,',
            "AND(ISNUMBER(Inputs!$E$11),OR(Inputs!$E$11<Matrix!$I$31))),1,0))",
        ),
    ),
    (
        ("Matrix", "Result", "Term Loan B", "CLO portfolio"),
        joined(
            '=IF(OR(Inputs!$F$5="",Matrix!$I$94=""),"",IF(AND(INDEX(Matrix!$B$55:$F$59,',
            "Inputs!$F$5,Matrix!$I$94)<Matrix!$G$76,Matrix!$C$102=1),Matrix!$G$76,",
            "INDEX(Matrix!$B$55:$F$59,Inputs!$F$5,Matrix!$I$94)))",
        ),
    ),
    (
        ("Matrix", "Portfolio result", "CLO portfolio", "Result"),
        joined(
            "=IF(SUM(Matrix!$B$86:$B$90)=0,",
            'IF(COUNT(Matrix!$B$86:$B$90)=ROWS(Matrix!$B$86:$B$90),"n/a",""),',
            'IF(OR(Inputs!$F$5="",COUNT(Matrix!$I$102:$I$106)=0),"",',
            "MIN(Matrix!$I$102:$I$106)))",
        ),
    ),
    (
        ("Matrix", "Portfolio result", "High-yield bond fund (JNK)", "Result"),
        joined(
            "=IF(SUM(Matrix!$E$86:$E$90)=0,",
            'IF(COUNT(Matrix!$E$86:$E$90)=ROWS(Matrix!$E$86:$E$90),"n/a",""),"")',
        ),
    ),
    (
        ("Snapshot", "Recommendation", "CLO portfolio", "Proposed"),
        joined(
            "=IF(ISNUMBER(Matrix!$I$80),INDEX(Matrix!$K$65:$K$69,Matrix!$I$80),",
            "Matrix!$I$80)",
        ),
    ),
    (
        ("Snapshot", "Recommendation", "CLO portfolio", "Recommendation"),
        lambda book: (
            f'=IF({rec_ref(book, "Analyst view")}<>"",{rec_ref(book, "Analyst view")},'
            f"{rec_ref(book, 'Proposed')})"
        ),
    ),
    (
        ("Snapshot", "Recommendation", "CLO portfolio", "Status"),
        lambda book: (
            f'=IF({rec_ref(book, "Recommendation")}="","",'
            f'IF({rec_ref(book, "Recommendation")}="n/a","",'
            f'IF({rec_ref(book, "Confirm")}<>"","confirmed","proposed")))'
        ),
    ),
    (
        ("Snapshot", "Recommendation", "CLO portfolio", "Weight (%)"),
        "=Matrix!$C$21",
    ),
    (
        ("Snapshot", "Capital structure", "Term Loan B", "Proposed recommendation"),
        joined(
            '=IF(Inputs!$F$5="","",IF(Inputs!$B$11="loan",IF(Matrix!$K$94="","",',
            "INDEX(Matrix!$K$65:$K$69,INDEX(Matrix!$B$55:$F$59,Inputs!$F$5,Matrix!$K$94))),",
            '""))',
        ),
    ),
    (
        ("Inputs", "Equity value", "Enterprise value", "Value"),
        enterprise_value_text,
    ),
    (
        ("Snapshot", "Capital structure", "Term Loan B", "% EV"),
        '=""',  # T4.18 states own currency but does not state the principal's scale
    ),
    (
        ("Snapshot", "Key figures", "Value", "Net leverage"),
        lambda book: f"={model_ref(book, 'Credit metrics', 'Net leverage', 'FY2025')}",
    ),
    (
        ("Snapshot", "Key figures", "Value", "Interest cover"),
        lambda book: f"={model_ref(book, 'Credit metrics', 'Interest cover', 'FY2025')}",
    ),
    (
        ("Snapshot", "Key figures", "Value", "Valuation"),
        '=IF(COUNT(Matrix!$I$94:$K$98)=0,"",MIN(Matrix!$I$94:$K$98))',
    ),
    (
        ("Matrix", "Held by", "Term Loan B", CLO),
        joined(
            '=IF(OR(Inputs!$F$5="",Matrix!$I$94=""),"",IF(AND(INDEX(Matrix!$B$55:$F$59,',
            "Inputs!$F$5,Matrix!$I$94)<Matrix!$G$76,Matrix!$C$102=1),",
            'REPLACE(IF(Matrix!$C$122=1,"; "&Matrix!$E$118,"")',
            '&IF(Matrix!$F$122=1,"; "&Matrix!$G$118,"")',
            '&IF(Matrix!$I$122=1,"; "&Matrix!$I$118,"")',
            '&IF(Matrix!$K$122=1,"; "&Matrix!$K$118,""),1,2,""),""))',
        ),
    ),
    (
        ("Snapshot", "Recommendation", CLO, "Held to MW"),
        joined(
            "=IF(Matrix!$I$80=Matrix!$G$76,IF(SUMPRODUCT((Matrix!$I$102:$I$106=Matrix!$G$76)",
            '*(Matrix!$G$110:$G$114=""))=0,REPLACE(IF(Matrix!$E$130=1,"; "&Matrix!$E$118,"")',
            '&IF(Matrix!$G$130=1,"; "&Matrix!$G$118,"")',
            '&IF(Matrix!$I$130=1,"; "&Matrix!$I$118,"")',
            '&IF(Matrix!$K$130=1,"; "&Matrix!$K$118,""),1,2,""),""),"")',
        ),
    ),
    (
        ("Matrix", "Limit names", CLO, "Limit 1"),
        '=IF(Matrix!$G$21="","",Matrix!$G$21)',
    ),
    (
        ("Matrix", "Limit names", CLO, "Limit 2"),
        '=REPLACE(Matrix!$A$26,1,16,"")',
    ),
    (
        ("Matrix", "Limit names", CLO, "Limit 4"),
        '=REPLACE(Matrix!$A$31,1,16,"")',
    ),
    (
        ("Matrix", "Limit hits", "Term Loan B", f"{CLO} / Limit 1"),
        '=IF(Matrix!$G$21<>"",1,0)',
    ),
    (
        ("Matrix", "Limit hits", "Term Loan B", f"{CLO} / Limit 2"),
        joined(
            '=IF(IF(Inputs!$C$11="IG",Matrix!$C$26,IF(Inputs!$C$11="BB",Matrix!$E$26,',
            'IF(Inputs!$C$11="B",Matrix!$G$26,IF(Inputs!$C$11="CCC",Matrix!$I$26,',
            'IF(Inputs!$C$11="Unrated",Matrix!$K$26,"")))))="breached",1,0)',
        ),
    ),
    (
        ("Matrix", "Limit hits", "Term Loan B", f"{CLO} / Limit 4"),
        "=IF(AND(ISNUMBER(Inputs!$E$11),Inputs!$E$11<Matrix!$I$31),1,0)",
    ),
    (
        ("Matrix", "Limits holding at 3", CLO, "Limit 2"),
        "=IF(SUMPRODUCT((Matrix!$I$102:$I$106=Matrix!$G$76)*(Matrix!$F$122:$F$126=1))>0,1,0)",
    ),
    (
        ("Snapshot", "Capital structure", "Term Loan B", "Status"),
        lambda book: (
            f'=IF({cap_ref(book, "Proposed recommendation")}="","",'
            f'IF({cap_ref(book, "Confirm")}<>"","confirmed","proposed"))'
        ),
    ),
]


@pytest.mark.parametrize(("where", "text"), PINNED, ids=[" / ".join(w[1:]) for w, _ in PINNED])
def test_each_kind_of_formula_is_written_exactly_so(book, where, text):
    sheet, block, row, column = where
    assert text_of(book, sheet, block, row, column) == (text(book) if callable(text) else text)


def test_the_formula_cells_of_a_row_follow_the_instrument_not_a_neighbour(book):
    first = text_of(book, "Matrix", "Valuation", "Revolving Credit Facility", LVLN)
    assert first.startswith('=IF(Matrix!$E$95="","",')
    assert "Matrix!$E$94" not in first


# The old `Relative value: loans` / `bonds` blocks are gone (CS-R10, CS-R15; `absent_blocks`): their
# formula pins and card tests are removed. The one Peers and relative value table is pinned by
# `test_credit_snapshot_layout.py`.


def test_the_credit_score_tile_reads_factor_count_and_direction_on_its_second_line(book, bare):
    """CS-R15 (RD2): `Assessments: Credit direction` is the Credit Score tile's second line,
    `17 factors · stable`: the factor count and the direction from the handoff (the `full` case's
    CP-2 holds 17 Levels and Credit Direction `Stable`). No arrow row remains; the direction is not
    on `Inputs` (`Inputs` carries Management, Sector Outlook and Sponsor Quality only)."""
    for opened in (book, bare):
        assert not listed(opened, "Key figures", row="Direction")
    reading = cell_of(book, block="Key figures", row="Reading", column="Credit Score")
    assert reading.value == "17 factors · stable"
    assert not listed(book, "Assessments", row="Credit Direction", sheet="Inputs")


# --- A run with no scorecard ----------------------------------------------------------------------


def test_with_no_scorecard_the_credit_score_is_an_empty_dotted_cell_the_analyst_fills(bare):
    """CS-2, CS-R11: the analyst's cell has no fill and a dotted `1D4ED8` bottom border; a formula
    reads it, so it holds no placeholder word."""
    (row,) = listed(
        bare, "Credit Score from factors", sheet="Inputs", row="Credit Score", kind="analyst"
    )
    cell = bare[row["Sheet"]][row["Cell"]]
    assert cell.value is None and cell.fill.fill_type is None
    assert cell.border.bottom.style == "dotted" and cell.border.bottom.color.rgb[-6:] == "1D4ED8"
    tile = text_of(bare, "Snapshot", "Key figures", "Value", "Credit Score")
    here = f"Inputs!${cell.column_letter}${cell.row}"
    assert tile == f'=IF({here}="","",{here})'


# --- Dropdowns ------------------------------------------------------------------------------------


def lists(book, sheet):
    return {
        frozenset(str(v.sqref).split()): v.formula1
        for v in book[sheet].data_validations.dataValidation
        if v.type == "list"
    }


def addresses(book, block, column, sheet, kind):
    return frozenset(
        r["Cell"]
        for r in sources(book)
        if (r["Sheet"], r["Block"], r["Column"], r["Kind"]) == (sheet, block, column, kind)
    )


def test_the_instrument_dropdowns_offer_the_types_and_the_reference_buckets(book):
    found = lists(book, "Inputs")
    types = addresses(book, "Instruments", "Type", "Inputs", "analyst")
    buckets = addresses(book, "Instruments", "Rating bucket", "Inputs", "analyst")
    assert found[types] == '"loan,bond"'
    assert found[buckets] == '"' + ",".join(rp.BUCKET_NAMES) + '"'
    assert "Unrated" in rp.BUCKET_NAMES and found[buckets].count("Unrated") == 1
    units = addresses(book, "Reference unit", "Unit", "Inputs", "analyst")
    assert found[units] == '"basis points,percent"'
    assert len(found) == 4  # and the EV period (CS-R15 moved it here)


def test_the_recommendation_dropdowns_offer_the_five_names_from_the_matrix_cells(book):
    found = lists(book, "Snapshot")
    views = addresses(book, "Recommendation", "Analyst view", "Snapshot", "analyst")
    proposals = addresses(
        book, "Capital structure", "Proposed recommendation", "Snapshot", "formula"
    )
    assert len(found) == 2 and found[views] == found[proposals]  # the EV period is on `Inputs`
    first = cell_of(book, block="Scales", row="Recommendation 1", column="Name", sheet="Matrix")
    last = cell_of(book, block="Scales", row="Recommendation 5", column="Name", sheet="Matrix")
    assert (
        found[views]
        == f"Matrix!${first.coordinate[0]}${first.row}:${last.coordinate[0]}${last.row}"
    )
    names = [book["Matrix"].cell(row, first.column).value for row in range(first.row, last.row + 1)]
    assert names == list(rec.RECOMMENDATION_NAMES)


def test_every_dropdown_cell_is_an_analyst_cell_or_a_proposal_the_analyst_may_overwrite(book):
    kinds = {(r["Sheet"], r["Cell"]): r["Kind"] for r in sources(book)}
    for sheet in READER_SHEETS:
        for validation in book[sheet].data_validations.dataValidation:
            for cell in str(validation.sqref).split():
                assert kinds[sheet, cell] in ("analyst", "formula"), (sheet, cell)


def test_the_recommendation_chips_colour_the_five_names_and_never_in_yellow(book):
    rules = {}
    for item in book["Snapshot"].conditional_formatting:
        for rule in item.rules:
            if rule.type == "cellIs":
                rules.setdefault(str(item.sqref), []).append(
                    (rule.formula[0].strip('"'), rule.dxf.fill.bgColor.rgb[-6:])
                )
    assert len(rules) == 2
    for sqref, found in rules.items():
        assert [name for name, _ in found] == list(rec.RECOMMENDATION_NAMES), sqref
        assert [c for _, c in found] == list(writer.CHIP_COLOURS)
        assert all(re.fullmatch(r"[A-Z]+[0-9]+", c) for c in sqref.split())


# --- Layout the formulas rely on, and the leak pattern --------------------------------------------


def test_the_reference_unit_card_has_one_header_over_its_cells(book):
    headers = [
        r for r in listed(book, "Reference unit", sheet="Inputs") if r["Row"].startswith("(header")
    ]
    assert [r["Row"] for r in headers] == ["(header)"]


@pytest.mark.parametrize(
    "text",
    ["CP-1A", "cp-1a", "see cp-2 here", "report.JSON", "notes.Parquet", "x." + "a" * 7]
    + ["A" * 64, "a" * 64, "0123456789ABCDEF" * 4],
)
def test_a_module_id_file_name_or_hash_in_any_case_is_a_leak(text):
    assert writer._leaks(text, "run-1")


@pytest.mark.parametrize(
    "text", ["Cash generation improved.", "EBITDA rose 4.5% in FY2025", "a" * 63, "x.abcdefgh"]
)
def test_ordinary_sentences_are_not_leaks(text):
    assert not writer._leaks(text, "run-1")


def test_each_reference_says_which_asset_types_an_issuers_instruments_can_be_read_in(full):
    kinds = {v.name: (v.kind, v.eligible) for v in full.references}
    assert kinds == {
        CLO: ("clo", ("loan",)),
        LVLN: ("loan_index", ("loan",)),
        "High-yield bond fund (JNK)": ("hy_index", ("bond",)),
    }
    custom = rp.custom("Own book")
    assert snap._eligible(custom) == ("loan", "bond")
    assert snap._eligible(rp.custom("Own loans", asset_type="loan")) == ("loan",)


# --- Fix round 1 ----------------------------------------------------------------------------------


def opened_from(snapshot):
    return load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))


def with_cp2(text, tmp_path):
    from deploy_vii.context import load_context

    handoffs = {m: p.read_bytes() for m, p in cs.ALL_MODULES.items()} | {"CP-2": text.encode()}
    run = snap.SnapshotRun(
        cs.ISSUER_NAME,
        cs.AS_OF,
        "credit_snapshot",
        cs.CASES["full"].run_id,
        handoffs,
        load_context(cs.context_bytes()),
        [],
    )
    return snap.gather(run)


def test_an_emphasised_level_or_view_is_the_value_cp2_read_with_its_text_kept_on_sources(tmp_path):
    text = (cs.HANDOFFS / "CP-2.md").read_text(encoding="utf-8")
    text = text.replace("| Liquidity | 2 |", "| Liquidity | **5** |")
    text = text.replace("| Maturity profile | 3 |", "| Maturity profile | `3` |")
    text = text.replace("| Credit Direction | Stable |", "| Credit Direction | **Stable** |")
    opened = opened_from(with_cp2(text, tmp_path))
    liquidity = listed(opened, "Scorecard", row="Liquidity", column="Level")
    (row,) = liquidity
    assert row["Kind"] == "computed" and row["Handoff text"] == "5"
    cell = opened["Snapshot"][row["Cell"]]
    assert cell.value == 5 and cell.number_format == "0"
    written = [
        r
        for r in sources(opened)
        if (r["Block"], r["Row"], r["Column"]) == ("Scorecard", "Liquidity", "As written")
    ]
    assert [(r["Kind"], r["Handoff text"], r["Sheet"]) for r in written] == [
        ("copied", "**5**", "Sources")
    ]
    assert written[0]["Module"] == "CP-2" and written[0]["Line"] == row["Line"]
    # RD2: the emphasised direction is read as `Stable` and shows on the tile's second line
    (second,) = listed(opened, "Key figures", row="Reading", column="Credit Score")
    assert second["Kind"] == "computed"
    assert opened["Snapshot"][second["Cell"]].value == "17 factors · stable"
    assert not listed(opened, "Assessments", row="Credit Direction", sheet="Inputs")
    maturity = cell_of(opened, block="Scorecard", row="Maturity profile", column="Level")
    assert maturity.value == 3
    # A plain one is still the handoff's own text.
    (scale,) = listed(opened, "Scorecard", row="Scale", column="Level")
    assert scale["Kind"] == "copied"
    assert not [r for r in sources(opened) if (r["Row"], r["Column"]) == ("Scale", "As written")]


def test_the_tiles_mirror_the_models_latest_period(tmp_path):
    """CS-R9 (RD1 item 3): in the retained TransDigm case the latest period of the Model's
    selection is FY2024 (the handoff lists FY2023 first); Liquidity is `=Model!` of the Cash row
    there (the Liquidity row is `–`) and says so on its second line; Net leverage is `=Model!` of
    the Credit metrics row in that column."""
    built = cs.build_case(tmp_path, cs.CASES["tdg_cp1"])
    opened = opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))
    liquidity = cell_of(opened, block="Key figures", row="Value", column="Liquidity")
    assert liquidity.value == f"={model_ref(opened, 'Balance sheet', 'Cash', 'FY2024')}"
    assert opened["Model"][liquidity.value[len("=Model!") :].replace("$", "")].value == 6261
    leverage = cell_of(opened, block="Key figures", row="Value", column="Net leverage")
    assert leverage.value == f"={model_ref(opened, 'Credit metrics', 'Net leverage', 'FY2024')}"
    reading = cell_of(opened, block="Key figures", row="Reading", column="Liquidity").value
    assert "cash only" in reading.lower() and "FY2024" in reading


def test_a_tile_is_a_mirror_of_the_model_not_the_handoffs_own_net_debt_to_ebitda_row(book):
    """CS-R9: Net leverage mirrors the Model's Credit metrics row, never today's copied `Net debt /
    EBITDA` row of the handoff (4.08 in `full`); whatever the Model shows there, the tile shows."""
    tile = cell_of(book, block="Key figures", row="Value", column="Net leverage")
    assert tile.value == f"={model_ref(book, 'Credit metrics', 'Net leverage', 'FY2025')}"
    assert not listed(book, "Capital structure totals")


def test_the_enterprise_value_reads_the_period_the_analyst_picks(book):
    (period,) = listed(book, "Equity value", row="EV period", kind="analyst", sheet="Inputs")
    assert book["Inputs"][period["Cell"]].value is None
    found = lists(book, "Inputs")
    assert found[frozenset({period["Cell"]})] == '"FY2025,FY2024"'
    text = text_of(book, "Inputs", "Equity value", "Enterprise value", "Value")
    assert text.count('="FY2024"') == 2 and text.count('="FY2025"') == 2
    assert not hasattr(fx._Builder, "_first") and not hasattr(fx._Builder, "_column")


def test_unscaled_t418_principal_yields_blank_percent_of_ev(book):
    text = text_of(book, "Snapshot", "Capital structure", "Term Loan B", "% EV")
    assert text == '=""'


def test_a_unit_that_differs_by_period_is_a_gap_not_the_first_periods_unit(tmp_path):
    lines = (cs.HANDOFFS / "CP-1.md").read_text(encoding="utf-8").split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("### Net debt data"))
    rows = [i for i in range(start, len(lines)) if lines[i].startswith("|")][2:4]
    edited = list(lines)
    edited[rows[1]] = edited[rows[1]].replace("GBP millions", "GBP thousands")
    handoffs = {m: p.read_bytes() for m, p in cs.ALL_MODULES.items()}
    handoffs["CP-1"] = "\n".join(edited).encode()
    shot = snap.gather(snap.SnapshotRun(cs.ISSUER_NAME, cs.AS_OF, "x", "r", handoffs, None, []))
    units = {
        (c.block, c.row): (c.kind, c.text)
        for c in shot.cells()
        if c.column == "Unit" and c.row in ("Net debt", "Cash")
    }
    assert units["Capital structure totals", "Net debt"] == ("gap", "unit differs by period")
    assert units["Financials", "Cash"] == ("gap", "unit differs by period")


def test_each_proposal_has_a_dotted_confirm_cell_and_a_proposed_tag(book):
    """CS-2, CS-R11: the confirm cell is an analyst cell (no fill, dotted bottom border)."""
    (confirm,) = listed(book, "Capital structure", row="Term Loan B", column="Confirm")
    assert confirm["Kind"] == "analyst"
    assert len(listed(book, "Capital structure", column="Confirm", kind="analyst")) == 5
    for row in listed(book, "Capital structure", column="Confirm", kind="analyst"):
        cell = book[row["Sheet"]][row["Cell"]]
        assert cell.value is None and cell.fill.fill_type is None
        assert cell.border.bottom.style == "dotted"
        assert cell.border.bottom.color.rgb[-6:] == "1D4ED8"
    status = text_of(book, "Snapshot", "Capital structure", "Term Loan B", "Status")
    assert '"confirmed","proposed"' in status


@pytest.fixture(scope="module")
def with_bonds(tmp_path_factory):
    from datetime import date
    from decimal import Decimal

    built = cs.build_case(tmp_path_factory.mktemp("bonds"), cs.CASES["full"])
    names = ("Ab", "Bc", "Cd", "De", "Ef", "Fg")
    positions = tuple(
        rp.Position(
            i, borrower=n, asset_type="bond", rating_bucket="BB", margin=Decimal(400 + 10 * i)
        )
        for i, n in enumerate(names, 1)
    )
    fund = rp.Portfolio(
        *("jnk", "High-yield bond fund (JNK)", "hy_index", date(2026, 3, 19), cs.STORED_AT, ()),
        positions,
        columns_found=(("borrower", "Name"), ("margin", "Spread")),
    )
    built.stores.standing.save(fund)
    return opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))


BONDS = [
    (
        ("Snapshot", "Capital structure", "4.50% Senior Notes 2030", "Proposed recommendation"),
        joined(
            '=IF(Inputs!$F$5="","",IF(Inputs!$B$14="loan",IF(Matrix!$I$97="","",',
            "INDEX(Matrix!$K$66:$K$70,INDEX(Matrix!$B$56:$F$60,Inputs!$F$5,Matrix!$I$97))),",
            'IF(Inputs!$B$14="bond",IF(Matrix!$K$97="","",INDEX(Matrix!$K$66:$K$70,',
            'INDEX(Matrix!$B$56:$F$60,Inputs!$F$5,Matrix!$K$97))),"")))',
        ),
    ),
    (
        ("Matrix", "Median (bp)", "4.50% Senior Notes 2030", "High-yield bond fund (JNK)"),
        joined(
            '=IF(Matrix!$E$89<>1,"",IF(OR(Inputs!$C$14="",NOT(OR(Inputs!$L$8="percent",',
            'Inputs!$L$8="basis points"))),"",IF(N(IF(AND(Inputs!$B$14="bond",',
            'Inputs!$C$14="BB"),Matrix!$D$17,""))>=5,IF(AND(Inputs!$B$14="bond",',
            'Inputs!$C$14="BB"),Matrix!$C$17,"")*IF(Inputs!$L$8="percent",100,1),"")))',
        ),
    ),
]


@pytest.mark.parametrize(("where", "text"), BONDS, ids=[" / ".join(w[1:]) for w, _ in BONDS])
def test_the_bond_branches_are_written_exactly_so(with_bonds, where, text):
    sheet, block, row, column = where
    assert text_of(with_bonds, sheet, block, row, column) == text


def test_held_by_is_blank_for_a_reference_with_no_limit_to_breach(book):
    assert not [r for r in listed(book, "Held by", sheet="Matrix") if r["Column"] == LVLN]
    assert [r for r in listed(book, "Held by", sheet="Matrix") if r["Column"] == CLO]


def test_held_to_mw_names_every_limit_in_matrix_order_not_the_first_held_row(book):
    text = text_of(book, "Snapshot", "Recommendation", CLO, "Held to MW")
    assert "MATCH" not in text and "INDEX" not in text
    assert text.count('"; "&') >= 2
    assert text.startswith("=IF(") and "REPLACE(" in text


# --- A realistic constraints file ---------------------------------------------------------------

EXCEL_FORMULA_CHARACTERS, EXCEL_NESTING = 8192, 64
RATING_ROWS = (
    *("CCC max", "Caa max", "B and below max", "B3 and below max", "Unrated max", "NR max"),
    *("CCC and below max", "BB and below max", "Caa1 and below max", "Caa2 and below max"),
    *("Caa3 and below max", "B2 and below max", "B1 and below max", "Ba3 and below max"),
    *("Ba2 and below max", "Ba1 and below max", "Caa1 max", "Caa2 max", "Caa3 max", "B3 max"),
)
SECTOR_ROWS = ("Industrials", "Utilities", "Healthcare", "Software", "Retail", "Media")


def sixty_limits():
    """Sixty constraints rows: 20 rating (breached), 30 sector (Industrials at 0.0% headroom),
    two price floors and eight others that pass."""
    limit, rows = cs._limit, []

    def add(*row):
        rows.append(limit(len(rows) + 1, *row))

    for i in range(20):
        add("Rating", RATING_ROWS[i], "≤ 7.5% NAV", "8.0%", "-0.5%", "Breach")
    for i in range(30):
        name = "Industrials max" if i == 0 else f"{SECTOR_ROWS[i % 6]} sector {i} max"
        hit = i == 0
        add(
            "Sector",
            name,
            "≤ 15% NAV",
            "15.0%" if hit else "8.0%",
            "0.0%" if hit else "7.0%",
            "Breach" if hit else "Pass",
        )
    add("Price", "Minimum price", "≥ 90")
    add("Price", "Minimum purchase price", "≥ 80")
    for i in range(8):
        add("Concentration", f"Top {i + 1} obligors", "≤ 10% NAV", "4.0%", "6.0%", "Pass")
    return tuple(rows)


@pytest.fixture(scope="module")
def sixty():
    positions = tuple(
        rp.Position(
            n,
            borrower=f"Holder {n}",
            asset_type="loan",
            rating_bucket=bucket,
            discount_margin=D(level),
            margin=None,
        )
        for n, (bucket, level) in enumerate((b, v) for b, vs in SIXTY_BUCKETS.items() for v in vs)
    )
    port = rp.Portfolio(
        rp.CLO.key,
        rp.CLO.name,
        rp.CLO.kind,
        date(2026, 3, 20),
        cs.STORED_AT,
        (),
        positions,
        sixty_limits(),
        columns_found=(("borrower", "Borrower Name"), ("discount_margin", "Mid 3Y DM")),
    )
    handoffs = {m: p.read_bytes() for m, p in cs.ALL_MODULES.items()}
    run = snap.SnapshotRun(
        cs.ISSUER_NAME,
        cs.AS_OF,
        "credit_snapshot",
        cs.CASES["full"].run_id,
        handoffs,
        load_context(cs.context_bytes()),
        [(rp.CLO, port), (rp.LVLN, None), (rp.JNK, None)],
    )
    snapshot = snap.gather(run)
    view = snapshot.references[0]
    assert len(view.rating_limits) == 20 and len(view.breached) == 1 and len(view.price_floors) == 2
    return load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))


SIXTY_BUCKETS = {
    "BB": ["250", "275", "300", "325", "350"],
    "B": ["400", "425", "450", "475", "500"],
    "CCC": ["800", "850", "900", "950", "1000"],
    "Unrated": ["500", "550", "600", "650", "700"],
}


def depth_of(text):
    depth = deepest = 0
    for char in re.sub(r'"[^"]*"', "", text):
        depth += (char == "(") - (char == ")")
        deepest = max(deepest, depth)
    return deepest


def test_no_formula_exceeds_excel_limits_on_a_sixty_row_constraints_file(sixty):
    found = formulas(sixty)
    assert len(found) > 100
    long = [(s, c, len(t)) for s, c, t in found if len(t) > EXCEL_FORMULA_CHARACTERS]
    deep = [(s, c) for s, c, t in found if depth_of(t) > EXCEL_NESTING]
    assert not long and not deep


def test_held_names_are_never_cut(sixty):
    clo = [
        r for r in listed(sixty, "Limit names", sheet="Matrix", kind="formula") if r["Row"] == CLO
    ]
    assert len(clo) == 23
    for block, row, column in (("Held by", "Term Loan B", CLO), ("Limit names", CLO, "Limit 2")):
        assert "MID(" not in text_of(sixty, "Matrix", block, row, column)
    mw = text_of(sixty, "Snapshot", "Recommendation", CLO, "Held to MW")
    assert "MID(" not in mw and "REPLACE(" in mw
    expected = [
        row["Cell"]
        for block in ("Rating limits", "Price floors")
        for row in listed(sixty, block, sheet="Matrix", column="Row label")
        if row["Row"].startswith(f"{CLO} ")
    ]
    assert len(expected) == 22
    names = [text_of(sixty, "Matrix", "Limit names", CLO, f"Limit {k}") for k in range(1, 24)]
    assert names[0].startswith("=IF(Matrix!$") and '="",""' in names[0]
    named = [re.fullmatch(r'=REPLACE\(Matrix!\$([A-Z]+)\$([0-9]+),1,16,""\)', n) for n in names[1:]]
    assert all(named)
    assert ["".join(m.group(1, 2)) for m in named] == expected


# The relative value cards (index and peer rows) are gone with `Relative value: loans` and `bonds`
# (CS-R10, CS-R15). Their tests are removed; the one Peers table is keyed in the layout file.


def test_with_no_readable_instrument_every_portfolio_result_is_blank_never_n_a(tmp_path):
    """Ruling PM-e: n/a needs every instrument's type known (T3-i); with no instrument read, none
    is. The result is `=""`, so the gap on Inputs stays the visible fact."""
    handoffs = dict(cs.CASES["full"].handoffs)
    text = handoffs["CP-1"].read_text(encoding="utf-8")
    old = "| Instrument | Type | Asset type | Carrying Value |"
    assert old in text
    handoffs["CP-1"] = tmp_path / "CP-1.md"
    handoffs["CP-1"].write_text(
        text.replace(old, "| Facility | Type | Asset type | Carrying Value |", 1), "utf-8"
    )
    built = cs.build_case(tmp_path / "ws", replace(cs.CASES["full"], handoffs=handoffs))
    shot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    assert [c.kind for c in shot.cells() if c.block == "Instruments"] == ["gap"]
    opened = opened_from(shot)
    results = [r for r in sources(opened) if r["Block"] == "Portfolio result"]
    assert [r["Handoff text"] for r in results if r["Kind"] == "formula"] == ['=""'] * len(
        shot.references
    )


# --- Period labels in formulas and lists (L1, ruling PM-g) ---------------------------------------


def relabelled(tmp_path, label):
    """Synthetic Northbridge Holdings plc, 2026-03-31, amended pinned period labels."""
    text = cs.ALL_MODULES["CP-1"].read_text()
    text = text.replace("| Line item | FY2025 |", f"| Line item | {label} |", 1)
    text = text.replace("| FY2025 / 2025-12-31 | 1,450", f"| {label} / 2025-12-31 | 1,450", 1)
    return cp1_book(text, tmp_path)


def ev_text(opened):
    return text_of(opened, "Inputs", "Equity value", "Enterprise value", "Value")


def ev_list(opened):
    (period,) = listed(opened, "Equity value", row="EV period", kind="analyst", sheet="Inputs")
    return lists(opened, "Inputs").get(frozenset({period["Cell"]}))


def test_a_double_quote_in_a_period_label_is_doubled_in_a_formula_literal(tmp_path):
    """RD3: the enterprise-value formula reads the Model's period cells, and the Model keeps a
    period whose label holds a quotation mark as a context row, not a column (PR C), so no branch
    of the formula can be built on `FY"25`. What stays true: an Excel literal doubles a quotation
    mark, and the built formula holds none undoubled. The old dropdown clause is unreachable (the
    label never reaches the list) and is dropped; the comma and length cases still reach it."""
    assert fx._literal('FY"25') == '"FY""25"'
    opened = relabelled(tmp_path, 'FY"25')
    text = ev_text(opened)
    assert '"FY"25"' not in text and text.replace('""', "").count('"') % 2 == 0
    title_and_headers = opened["Model"].iter_rows(min_row=1, max_row=4)
    assert not [c for row in title_and_headers for c in row if '"' in str(c.value)]


def test_a_comma_in_a_period_label_leaves_the_cell_plain_and_the_formula_whole(tmp_path):
    opened = relabelled(tmp_path, "FY25, restated")
    assert ev_list(opened) is None
    assert '="FY25, restated"' in ev_text(opened)


def test_a_period_list_over_255_characters_is_not_listable():
    """Excel refuses a literal list of more than 255 characters. A period whose label is that long
    has no Model operand, so the writer drops it before the list is built (P-L1, logged) and the
    workbook path cannot reach this limit; the limit itself is keyed on the predicate the comma
    case also goes through (the comma test above covers the no-dropdown branch end to end)."""
    assert fx._listable(("A" * 127, "B" * 127))  # 127 + 1 comma + 127 = 255
    assert not fx._listable(("A" * 128, "B" * 127))  # 256


def test_ordinary_period_labels_keep_their_dropdown(book):
    assert ev_list(book) == '"FY2025,FY2024"'


def absolute(cell):
    return f"{cell.parent.title}!${cell.column_letter}${cell.row}"


def test_a_capital_structure_figi_slot_is_not_a_mirror_of_inputs_and_has_no_bloomberg_id(book):
    """CS-R10, M11 (replaces the old FIGI and Bloomberg ID mirrors of `Inputs`): in the key's `full`
    case (no RV worksheet) every capital-structure FIGI slot is an analyst cell (its `FIGI`
    placeholder is keyed in the layout and look files), never an `=IF(Inputs!..)` formula; a
    worksheet join would make it a copied cell (keyed in the layout file). The block has no
    Bloomberg ID column. `Inputs` keeps both identifiers, joined-blank included
    (`test_only_a_joined_instruments_blank_identifier_may_be_named_empty`). Fails until D3."""
    for name in ("Term Loan B", "Revolving Credit Facility", "Receivables facility"):
        (slot,) = listed(book, "Capital structure", row=name, column="FIGI")
        assert slot["Kind"] == "analyst" and book["Snapshot"][slot["Cell"]].data_type != "f"
    assert not listed(book, "Capital structure", column="Bloomberg ID")


def test_equity_and_cash_captions_identify_their_basis(book):
    """P-M1: each caption names its basis. When the net debt periods share one reporting unit the
    `Equity input unit` cell reads the Model's corner unit cell for either period (no per-period
    unit rows; those exist only where the units differ, keyed in
    `test_selected_period_equity_units_use_the_pinned_net_debt_rows`). Units compare by identity,
    not spelling (`US$m` and `USD millions` are one unit)."""
    sheet = book["Inputs"]  # CS-R15: the equity inputs and their captions moved to `Inputs`
    captions = {c.value for row in sheet.iter_rows() for c in row if c.data_type == "s"}
    assert "EV multiple (times)" in captions
    snap_captions = {
        c.value for row in book["Snapshot"].iter_rows() for c in row if c.data_type == "s"
    }
    assert "Liquidity (GBP millions)" in snap_captions  # D258 + RD11: KPI strip Liquidity tile
    assert "Equity value (selected net debt reporting unit)" in captions
    (corner,) = [
        r
        for r in sources(book)
        if (r["Sheet"], r["Block"], r["Row"], r["Column"]) == ("Model", "Header", "Unit", "Corner")
    ]
    assert book["Model"][corner["Cell"]].value == "GBP millions"
    assert not listed(
        book, "Equity value", row="FY2025 / 2025-12-31 net debt reporting unit", sheet="Inputs"
    )
    unit = f"Model!${corner['Cell'][0]}${corner['Cell'][1:]}"
    period = absolute(
        cell_of(book, block="Equity value", row="EV period", column="Value", sheet="Inputs")
    )
    assert text_of(book, "Inputs", "Equity value", "Equity input unit", "Value") == (
        f'=IF({period}="FY2025",{unit},IF({period}="FY2024",{unit},"Select a net debt period"))'
    )


def test_ev_bars_and_signed_moves_cover_only_the_intended_values(book):
    all_rows = sources(book)
    for sheet in ("Snapshot", "Inputs"):
        formatting = book[sheet].conditional_formatting
        for row in all_rows:
            if row["Sheet"] != sheet or row["Kind"] not in ("formula", "analyst"):
                continue
            cell = row["Cell"]
            rules = [rule for entry in formatting if cell in entry.sqref for rule in entry.rules]
            if row["Column"] == "% EV":
                (bar,) = [rule.dataBar for rule in rules if rule.type == "dataBar"]
                assert [(v.type, v.val) for v in bar.cfvo] == [("num", 0), ("num", 1)]
                assert bar.showValue is True and book[sheet][cell].number_format == "0.0%"
            elif row["Column"] in ("1M move", "YTD move", "1M change", "YTD change"):
                # Styling table: green text for positive, red for negative; no fill.
                assert [(r.formula, r.dxf.font.color.rgb[-6:]) for r in rules] == [
                    ([f"AND(ISNUMBER({cell}),{cell}>0)"], "15803D"),
                    ([f"AND(ISNUMBER({cell}),{cell}<0)"], "DC2626"),
                ]
                assert all(r.dxf.fill is None for r in rules)


def test_market_value_weight_is_15_digit_number_and_sources_keeps_all_28_digits(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    holdings = (
        rp.Position(1, borrower=cs.ISSUER_NAME, market_value=D(1), market_value_currency="GBP"),
        rp.Position(2, borrower="Another plc", market_value=D(2), market_value_currency="GBP"),
    )
    built.stores.standing.save(replace(cs.clo_portfolio(), positions=holdings))
    book = opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))
    # GBP 1 of GBP 3 = 33 and one third percent, to the mandated 28 significant digits.
    expected = "33.33333333333333333333333333"
    matrix = cell_of(book, sheet="Matrix", block="Issuer weight", row=CLO, column="Weight (%)")
    # D144: the weight is computed, so the cell is the number half-even to 15 significant digits
    # (33.3333333333333, written by hand) and Sources keeps the 28 digits as text.
    assert (matrix.data_type, matrix.value) == ("n", 33.3333333333333)
    assert matrix.number_format == "General"  # no other number in its row: the ruling's General
    (row,) = [r for r in sources(book) if (r["Sheet"], r["Cell"]) == ("Matrix", matrix.coordinate)]
    assert row["Handoff text"] == expected and row["Kind"] == "computed"
    assert text_of(book, "Snapshot", "Recommendation", CLO, "Weight (%)") == f"={absolute(matrix)}"


def test_a_partial_weight_is_words_and_both_rows_are_tall_enough_to_show_them(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    weights = (D("2.25"), None, None, D("97.75"))
    names = (cs.ISSUER_NAME, cs.ISSUER_NAME, cs.ISSUER_NAME, "Another plc")
    holdings = tuple(
        rp.Position(at, borrower=name, weight=weight)
        for at, (name, weight) in enumerate(zip(names, weights, strict=True), 1)
    )
    heights = {}
    for label, positions in (("partial", holdings), ("whole", (holdings[0], holdings[3]))):
        built.stores.standing.save(replace(cs.clo_portfolio(), positions=positions))
        book = opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))
        matrix = cell_of(book, sheet="Matrix", block="Issuer weight", row=CLO, column="Weight (%)")
        shown = cell_of(
            book, sheet="Snapshot", block="Recommendation", row=CLO, column="Weight (%)"
        )
        assert shown.value == f"={absolute(matrix)}"
        heights[label] = shown.parent.row_dimensions[shown.row].height
        if label == "partial":
            assert matrix.value == "partial: 2.25 (2 of 3 matched positions have no weight figure)"
        else:
            assert (matrix.data_type, matrix.value) == ("n", 2.25)
    # CS-1 / CS-R14: 61 characters in 3 grid columns of 4.5 units (13.5 units) at 1.15
    # characters a unit wrap to five lines of 12 pt + 3 pt padding (63 pt).
    assert heights["partial"] >= 63 > heights["whole"]


def test_held_to_mw_unions_two_binding_rules_and_a_natural_mw_suppresses_them(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    portfolio = replace(
        cs.clo_portfolio(),
        limits=(
            cs._limit(2, "Rating", "B and below max", "≤ 40% NAV", "42%", "-2%", "Breach"),
            cs._limit(3, "Price", "Minimum price", "≥ 90"),
        ),
    )
    built.stores.standing.save(portfolio)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = opened_from(snapshot)
    score = replace(snapshot.credit_score, score=1)
    # B median 450bp and BB median 300bp. Both +100bp give 1 before caps.
    rating = rec.Instrument("Term Loan B", "loan", "B", D(550), D(95))
    floor = rec.Instrument("Revolving Credit Facility", "loan", "BB", D(400), D(85))
    # BB at -50bp gives valuation 4 and a natural MW at credit score 1.
    natural = replace(floor, name="Natural MW", level_bp=D(250), price=D(95))
    for instrument, before, expected in (
        (rating, 1, ["B and below max"]),
        (floor, 1, ["Minimum price"]),
        (natural, 3, []),
    ):
        read = rec.portfolio_reading(score, [instrument], portfolio)
        assert (read.uncapped, read.recommendation) == (before, 3)
        assert [v.limit.parameter for v in read.capped_by] == expected
    capped = rec.portfolio_reading(score, [rating, floor], portfolio)
    assert capped.recommendation == 3 and len(capped.capped_by) == 1
    clean = rec.portfolio_reading(score, [floor, natural, rating], portfolio)
    assert clean.instrument == natural and clean.capped_by == ()

    # Inspect the workbook's union and natural-MW guard against the actual Matrix operands.
    def matrix(block, row, column):
        return absolute(cell_of(book, sheet="Matrix", block=block, row=row, column=column))

    def span(block, column):
        start = matrix(block, rating.name, column)
        last = matrix(block, "Receivables facility", column)
        return start + ":" + last.split("!")[1]

    cap = matrix("Credit Score rules", "Cap level", "Value")
    results = span("Result", CLO)
    terms = []
    for k, label in enumerate(("B and below max", "Minimum price"), 1):
        limit = f"Limit {k}"
        hits = span("Limit hits", f"{CLO} / {limit}")
        flags = text_of(book, "Matrix", "Limits holding at 3", CLO, limit)
        assert flags == f"=IF(SUMPRODUCT(({results}={cap})*({hits}=1))>0,1,0)"
        hold, name = matrix("Limits holding at 3", CLO, limit), matrix("Limit names", CLO, limit)
        terms.append(f'IF({hold}=1,"; "&{name},"")')
        named = text_of(book, "Matrix", "Limit names", CLO, limit)
        source = matrix(
            "Rating limits" if k == 1 else "Price floors", f"{CLO} / {label}", "Row label"
        )
        assert source in named
    result, held = matrix("Portfolio result", CLO, "Result"), span("Held by", CLO)
    assert text_of(book, "Snapshot", "Recommendation", CLO, "Held to MW") == (
        f'=IF({result}={cap},IF(SUMPRODUCT(({results}={cap})*({held}=""))=0,'
        f'REPLACE({"&".join(terms)},1,2,""),""),"")'
    )


def test_selected_period_equity_units_use_the_pinned_net_debt_rows(tmp_path):
    files = dict(cs.CASES["full"].handoffs)
    text = files["CP-1"].read_text()
    row = "| FY2024 / 2024-12-31 | 1,380.0 | 150.0 | 1,230.0 | GBP millions |"
    assert row in text
    files["CP-1"] = tmp_path / "units.md"
    files["CP-1"].write_text(text.replace(row, row.replace("GBP millions", "EUR thousands")))
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], handoffs=files))
    shot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = opened_from(shot)
    basis = text_of(book, "Inputs", "Equity value", "Equity input unit", "Value")
    period = absolute(
        cell_of(book, block="Equity value", row="EV period", column="Value", sheet="Inputs")
    )
    for label, written in (("FY2025", "GBP millions"), ("FY2024", "EUR thousands")):
        (entry,) = listed(
            book,
            "Equity value",
            row=f"{label} / {label[2:]}-12-31 net debt reporting unit",
            column="Value",
            sheet="Inputs",
        )
        amount = listed(book, "Balance sheet", row="Net debt", kind="copied", sheet="Model")
        (source,) = [r for r in amount if r["Column"].startswith(label)]
        assert (entry["Module"], entry["Section"], entry["Line"], entry["Handoff sha256"]) == (
            "CP-1",
            "Net debt data",
            source["Line"],
            shot.handoff_sha256["CP-1"],
        )
        target = book["Inputs"][entry["Cell"]]
        assert target.value == written
        assert f'{period}="{label}",{absolute(target)}' in basis
    ev = ev_text(book)
    currency = absolute(
        cell_of(book, block="Equity value", row="EV currency", column="Value", sheet="Inputs")
    )
    assert f'{currency}="EUR"' in ev and f'{currency}="GBP"' in ev
    # FY2024 debt is EUR thousands and reported EBITDA is GBP millions. Only the equity route fits.
    ebitda = cell_of(book, sheet="Model", block="Income statement", row="EBITDA", column="FY2024")
    assert absolute(ebitda) not in ev
    other = opened_from(replace(shot, model_handoffs={"CP-1": cs.ALL_MODULES["CP-1"].read_bytes()}))
    assert not listed(other, "Equity value", kind="copied", sheet="Inputs")


@pytest.mark.parametrize("debt_unit", ["GBP thousands", "unit not in handoff"])
def test_ebitda_multiple_requires_compatible_scale_and_known_reporting_unit(tmp_path, debt_unit):
    text = cs.ALL_MODULES["CP-1"].read_text()
    prefix, heading, remainder = text.partition("### Net debt data\n")
    table, next_heading, suffix = remainder.partition("### ")
    book = cp1_book(
        prefix + heading + table.replace("GBP millions", debt_unit) + next_heading + suffix,
        tmp_path,
    )
    formula = ev_text(book)
    ebitda = cell_of(book, sheet="Model", block="Income statement", row="EBITDA", column="FY2025")
    amount = cell_of(
        book, sheet="Model", block="Balance sheet", row="Net debt", column="FY2025 / 2025-12-31"
    )
    assert absolute(ebitda) not in formula
    assert (absolute(amount) in formula) == (debt_unit == "GBP thousands")


def cp1_book(text, tmp_path):
    files = dict(cs.CASES["full"].handoffs)
    files["CP-1"] = tmp_path / "source.md"
    files["CP-1"].write_text(text)
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], handoffs=files))
    return opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))


def test_percent_ev_requires_documented_comparable_principal_units(tmp_path, book):
    name = "4.50% Senior Notes 2030"
    assert text_of(book, "Snapshot", "Capital structure", name, "% EV") == '=""'
    text = cs.ALL_MODULES["CP-1"].read_text()
    text = text.replace(
        "in the instrument's own currency unless the Reporting Currency Amount column "
        "says otherwise",
        "GBP millions at the annual end",
    )
    text = text.replace("1,230.0 | GBP millions", "1,230.0 | GBP thousands")
    text = text.replace(
        "### T4.9 Calculation register",
        "Basis: NBG_annual_2025.pdf, page 82\n\n### T4.9 Calculation register",
        1,
    )
    opened = cp1_book(text, tmp_path)
    ratio = text_of(opened, "Snapshot", "Capital structure", name, "% EV")
    assert '="FY2025"' in ratio and '="FY2024"' not in ratio
    principal = absolute(cell_of(opened, block="Capital structure", row=name, column="Principal"))
    ev = absolute(
        cell_of(
            opened, block="Equity value", row="Enterprise value", column="Value", sheet="Inputs"
        )
    )
    assert f"{principal}/{ev}" in ratio


@pytest.mark.parametrize(
    ("section", "header", "new_value", "location"),
    [
        (
            "Net debt data",
            "Reporting unit",
            "GBP thousands",
            ("Balance sheet", "Net debt", "FY2025 / 2025-12-31"),
        ),
        (
            "T4.4 Income statement",
            "Unit",
            "GBP thousands",
            ("Income statement", "EBITDA", "FY2025"),
        ),
        (
            "T4.4 Income statement",
            "FY2025",
            "299.8",
            ("Income statement", "EBITDA", "FY2025"),
        ),
    ],
)
def test_ev_does_not_use_a_source_with_ambiguous_columns(
    tmp_path, section, header, new_value, location
):
    """Synthetic Northbridge Holdings plc, 2026-03-31, conflicting source units or values."""
    text = cs.ALL_MODULES["CP-1"].read_text()
    prefix, title, rest = text.partition(f"### {section}\n")
    assert title
    table, following, suffix = rest.partition("### ")
    lines = table.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| "))
    headers = [cell.strip() for cell in lines[start].strip("|").split("|")]
    position = headers.index(header) + 1
    duplicate = header if header == "FY2025" else f"**{header}**"
    for index in range(start, len(lines)):
        if not lines[index].startswith("|"):
            continue
        cells = lines[index].split("|")
        new = {start: f" {duplicate} ", start + 1: "---"}.get(index, f" {new_value} ")
        cells.insert(position + 1, new)
        lines[index] = "|".join(cells)
    opened = cp1_book(prefix + title + "\n".join(lines) + "\n" + following + suffix, tmp_path)
    block, row, period = location
    amount = cell_of(opened, sheet="Model", block=block, row=row, column=period)
    assert absolute(amount) not in ev_text(opened)
    if header == "FY2025":
        unique = cell_of(opened, sheet="Model", block=block, row=row, column="FY2024")
        assert absolute(unique) in ev_text(opened)


def test_ev_uses_no_net_debt_operand_for_two_amounts_on_the_same_date(tmp_path):
    """Synthetic Northbridge Holdings plc, 2026-03-31, conflicting debt at one reporting date."""
    text = cs.ALL_MODULES["CP-1"].read_text()
    row = next(
        line for line in text.splitlines() if line.startswith("| FY2025 / 2025-12-31 | 1,450")
    )
    text = text.replace(row, row + "\n" + row.replace("1,275.7", "1,199.0"), 1)
    opened = cp1_book(text, tmp_path)
    amount = cell_of(
        opened, sheet="Model", block="Balance sheet", row="Net debt", column="FY2025 / 2025-12-31"
    )
    assert absolute(amount) not in ev_text(opened)
    unique = cell_of(
        opened, sheet="Model", block="Balance sheet", row="Net debt", column="FY2024 / 2024-12-31"
    )
    assert absolute(unique) in ev_text(opened)


@pytest.mark.parametrize("reverse", [False, True])
def test_ev_same_short_period_preserves_distinct_dated_amounts_and_units(tmp_path, reverse):
    lines = cs.ALL_MODULES["CP-1"].read_text().splitlines()
    start = next(
        i for i, line in enumerate(lines) if line.startswith("| FY2025 / 2025-12-31 | 1,450")
    )
    debt = [
        lines[start].replace("FY2025", "LTM"),
        lines[start + 1].replace("FY2024", "LTM").replace("GBP millions", "GBP thousands"),
    ]
    lines[start : start + 2] = reversed(debt) if reverse else debt
    opened = cp1_book("\n".join(lines), tmp_path)
    labels = ev_list(opened).strip('"').split(",")
    assert {"LTM / 2025-12-31", "LTM / 2024-12-31"} <= set(labels) and "LTM" not in labels
    for dated, unit in (
        ("LTM / 2025-12-31", "GBP millions"),
        ("LTM / 2024-12-31", "GBP thousands"),
    ):
        amount = absolute(
            cell_of(opened, sheet="Model", block="Balance sheet", row="Net debt", column=dated)
        )
        assert f'="{dated}",IF(AND(ISNUMBER({amount})' in ev_text(opened)
        (source,) = listed(
            opened,
            "Equity value",
            row=f"{dated} net debt reporting unit",
            column="Value",
            sheet="Inputs",
        )
        assert opened["Inputs"][source["Cell"]].value == unit


def test_distinct_explicit_dates_on_debt_and_ebitda_keep_separate_ev_choices(tmp_path):
    text = cs.ALL_MODULES["CP-1"].read_text()
    text = text.replace(
        "| Line item | FY2025 | FY2024 |", "| Line item | FY2025 / 2025-09-30 | FY2024 |", 1
    )
    book = cp1_book(text, tmp_path)
    ev = ev_text(book)
    for label in ("FY2025 / 2025-12-31", "FY2025 / 2025-09-30"):
        assert ev.count(f'="{label}"') == 1
    assert '="FY2025"' not in ev


def test_retained_tdg_t418_usd_millions_can_be_compared_to_the_usd_millions_ev(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["tdg_cp1"])
    book = opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))
    ratio = text_of(book, "Snapshot", "Capital structure", "Tranche I", "% EV")
    principal = absolute(
        cell_of(book, block="Capital structure", row="Tranche I", column="Principal")
    )
    ev = absolute(
        cell_of(book, block="Equity value", row="Enterprise value", column="Value", sheet="Inputs")
    )
    assert f"{principal}/{ev}" in ratio
    assert '="FY2023"' in ratio and '="FY2024"' in ratio


@pytest.mark.parametrize(
    ("placement", "qualification"),
    [
        ("declaration", " Principal is an exception and uses thousands."),
        ("declaration", " Face amounts are shown in GBP 000s."),
        ("declaration", " Bond amounts are in £000s."),
        ("declaration", "\nBasis: Bond amounts are in £000s."),
        ("footer", "Principal amounts above are in GBP thousands."),
        ("footer", "Basis: Bond amounts are in £000s."),
        ("footer", "| Field | Unit |\n|---|---|\n| Principal | GBP thousands |"),
    ],
)
def test_qualified_principal_unit_declaration_is_withheld(tmp_path, placement, qualification):
    """Synthetic Northbridge Holdings plc, 2026-03-31, conflicting source scales."""
    text = cs.ALL_MODULES["CP-1"].read_text()
    original = next(
        line for line in text.splitlines() if line.startswith("All money columns below")
    )
    declaration = "All money columns below are GBP millions at the annual end."
    text = text.replace(original, declaration)
    if placement == "declaration":
        text = text.replace(declaration, declaration + qualification)
    else:
        heading = "### T4.9 Calculation register"
        assert heading in text
        text = text.replace(heading, f"{qualification}\n\n{heading}", 1)
    book = cp1_book(text, tmp_path)
    assert (
        text_of(book, "Snapshot", "Capital structure", "4.50% Senior Notes 2030", "% EV") == '=""'
    )


def test_an_r06_lead_on_the_principal_unit_declaration_keeps_the_declared_scale(tmp_path):
    """Reader metadata contract R06 puts a `Lead:` line on the declaration paragraph."""
    text = cs.ALL_MODULES["CP-1"].read_text()
    original = next(
        line for line in text.splitlines() if line.startswith("All money columns below")
    )
    declaration = "All money columns below are GBP millions at the annual end."
    plain = text.replace(original, declaration)
    led = plain.replace(declaration, "Lead: Debt amounts are in GBP millions\n" + declaration)
    name = "4.50% Senior Notes 2030"
    ratios = []
    for index, source in enumerate((plain, led)):
        folder = tmp_path / str(index)
        folder.mkdir()
        ratios.append(
            text_of(cp1_book(source, folder), "Snapshot", "Capital structure", name, "% EV")
        )
    assert ratios[0] != '=""'
    assert ratios[1] == ratios[0]


@pytest.mark.parametrize("undated_first", [True, False])
def test_single_dated_operand_precedes_bare_alias_in_same_table(tmp_path, undated_first):
    lines = cs.ALL_MODULES["CP-1"].read_text().splitlines()
    start = next(
        i for i, line in enumerate(lines) if line.startswith("| FY2025 / 2025-12-31 | 1,450")
    )
    dated = lines[start]
    bare = dated.replace("FY2025 / 2025-12-31", "FY2025").replace("1,275.7", "999.0")
    lines[start : start + 1] = [bare, dated] if undated_first else [dated, bare]
    book = cp1_book("\n".join(lines), tmp_path)
    cells = {
        name: cell_of(book, sheet="Model", block="Balance sheet", row="Net debt", column=name)
        for name in ("FY2025", "FY2025 / 2025-12-31")
    }
    ev = ev_text(book)
    assert absolute(cells["FY2025 / 2025-12-31"]) in ev
    assert absolute(cells["FY2025"]) not in ev


# --- D2 round 1: review findings (P-M1, A-M2) ------------------------------------------------


def built_book(tmp_path, name):
    cases = {**cs.CASES, **cs.MODEL_CASES}
    built = cs.build_case(tmp_path, cases[name])
    return opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))


@pytest.mark.parametrize(("name", "unit"), [("full", "GBP millions"), ("tdg_cp1", "US$m")])
def test_agreeing_net_debt_units_add_no_inputs_rows_and_the_unit_is_the_models(
    tmp_path, name, unit
):
    """P-M1 (review probe `d2-review/unexpected_cells.py`: the key lists no per-period unit row when
    the periods agree): the per-period `... net debt reporting unit` rows exist only where the units
    differ; otherwise `Equity input unit` reads the Model's shared unit cell."""
    book = built_book(tmp_path, name)
    rows = [
        r
        for r in sources(book)
        if r["Sheet"] == "Inputs" and str(r["Row"]).endswith("net debt reporting unit")
    ]
    assert rows == [], name
    text = text_of(book, "Inputs", "Equity value", "Equity input unit", "Value")
    (corner,) = re.findall(r"Model!\$([A-Z]+)\$([0-9]+)", text)[:1]
    shown = book["Model"][f"{corner[0]}{corner[1]}"].value
    assert snap._money_unit_parts(shown) == snap._money_unit_parts(unit)  # `US$m` is `USD millions`
    assert set(re.findall(r"Model!\$([A-Z]+)\$([0-9]+)", text)) == {corner}


@pytest.mark.parametrize(
    ("name", "heading", "line"),
    [
        (
            "interim",
            "Liquidity (GBP millions)",
            "Liquidity (cash and undrawn revolver), LTM FY2025",
        ),
        ("full", "Liquidity (GBP millions)", "Cash only, FY2025"),
    ],
)
def test_the_liquidity_tile_heading_never_says_cash_and_its_second_line_names_the_row(
    tmp_path, name, heading, line
):
    """A-M2 (RD11; review probe `d2-adversary/liquidity_header.py`): a tile mirroring the Model's
    Liquidity row (324.3 in the interim case) is not headed as cash."""
    book = built_book(tmp_path, name)
    (head,) = [
        r
        for r in sources(book)
        if (r["Sheet"], r["Block"], r["Row"], r["Column"])
        == ("Snapshot", "Key figures", "(header)", "Liquidity")
    ]
    assert book["Snapshot"][head["Cell"]].value == heading
    second = cell_of(book, block="Key figures", row="Reading", column="Liquidity")
    assert second.value == line


def test_partial_weight_height_sizes_each_portfolio_row_to_its_own_warning(tmp_path):
    """_height_text matches each Recommendation row to its own Matrix Issuer weight warning."""
    built = cs.build_case(tmp_path, cs.CASES["full"])
    p_clo = replace(
        cs.clo_portfolio(),
        positions=(
            rp.Position(1, borrower=cs.ISSUER_NAME, weight=D(2)),
            rp.Position(2, borrower=cs.ISSUER_NAME, weight=None),
            rp.Position(3, borrower="Another plc", weight=D(98)),
        ),
    )
    p_lvln = replace(
        cs.lvln_portfolio(),
        positions=tuple(
            rp.Position(i, borrower=cs.ISSUER_NAME, weight=D("2.25") if i == 1 else None)
            for i in range(1, 15)
        )
        + (rp.Position(15, borrower="Another plc", weight=D("97.75")),),
    )
    built.stores.standing.save(p_clo)
    built.stores.standing.save(p_lvln)
    book = opened_from(snap.gather(snap.load_run(built.folder, built.stores.both())))
    lvln_rec = cell_of(
        book, sheet="Snapshot", block="Recommendation", row=p_lvln.name, column="Weight (%)"
    )
    lvln_mat = cell_of(
        book, sheet="Matrix", block="Issuer weight", row=p_lvln.name, column="Weight (%)"
    )
    need_lines = writer._lines(str(lvln_mat.value), 13.5 * writer.CHARS_PER_UNIT)
    assert (
        lvln_rec.parent.row_dimensions[lvln_rec.row].height >= writer.LINE_POINTS * need_lines + 3
    )
