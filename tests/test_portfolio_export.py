"""The portfolio export (mandate, constraints and exposure report CSVs and a holdings workbook):
its checks with the holdings as the authority, the self-check command, and what the launcher tells
CP-0, CP-3 and CP-6 (ruling 2026-11-15-full-assessment-portfolio-workbook, "The export shape").

Every export here is SYNTHETIC (tools/synthetic_portfolio_exports.py), one per class of defect
the coordinating session found in the owner's export; no name or number is the owner's. Expected
findings are written by hand, with the arithmetic in the comment beside each. Offline only.
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from test_cpos_launch import context_file, issuer_folder

from deploy_vii.contracts import Span
from deploy_vii.inputs import portfolio_export as pe
from deploy_vii.inputs.__main__ import main as self_check
from deploy_vii.inputs.csv_text import CsvDecodeError, decode_csv_text
from deploy_vii.inputs.portfolio_export import Quantity, quantity, validate_export
from deploy_workflow.owners.cpos_launch import _readiness, prepare
from tools import synthetic_portfolio_exports as synth
from tools import synthetic_reference_portfolios as pack

RUN_DATE = date(2025, 3, 31)
REPORT = synth.EXPOSURE
BOOK = synth.HOLDINGS
MONITOR = synth.CONSTRAINTS
FIT = synth.FIT_CONSTRAINTS


def findings(spec: synth.Spec, run_date: date | None = RUN_DATE) -> list[tuple[str, ...]]:
    report = validate_export(synth.files(spec), run_date=run_date)
    return [(i.file, i.sheet, i.cell, i.problem) for i in report.issues]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("≤ 2.5% NAV", Quantity(Decimal("2.5"), "% NAV", "<=", places=1)),
        ("≥ Caa1 (numeric ≤ 17)", Quantity(Decimal(17), "rating number", "<=")),
        ("B1 (14.3)", Quantity(Decimal("14.3"), "rating number", places=1)),
        ("4.82 yrs", Quantity(Decimal("4.82"), "yrs", places=2)),
        ("313 bps", Quantity(Decimal(313), "bps")),
        ("2.7 notches", Quantity(Decimal("2.7"), "notches", places=1)),
        ("USD 300,000,000", Quantity(Decimal(300000000), "USD")),
        ("~100%", Quantity(Decimal(100), "%", approximate=True)),
        ("Info only", None),
        ("max 40 percent", None),
    ],
)
def test_figures_keep_their_unit_and_are_never_coerced(text, expected):
    assert quantity(text) == expected


def test_the_clean_export_passes_and_says_what_the_holdings_give():
    report = validate_export(synth.files(synth.clean()), run_date=RUN_DATE)
    assert report.lines() == ("OK: 6 parts, 7 holdings",)
    assert [role for _, role in report.files] == [
        *("mandate", "constraints", "constraints", "exposure", "holdings", "market")
    ]
    # Par 20 + 10 + 15 + 10 + 25 + 10 + 10 = 100m; at mid 20 + 9.8 + 15 + 9.9 + 25 + 10.1 + 10.2.
    # Margin (20x300 + 10x350 + 15x400 + 10x325 + 25x275 + 10x600 + 10x450) / 100 = 361.25;
    # yield (160 + 85 + 135 + 82.5 + 193.75 + 110 + 95) / 100 = 8.6125.
    assert report.recomputed == (
        "positions with a par: 7; par 100,000,000",
        "market value at mid of the 7 priced positions: 100,000,000",
        "borrowers: 6; tickers: 6; sectors: 3",
        "largest borrower: Aster Fictional Co, 29.80% of market value",
        "ten largest borrowers: 100.00% of market value",
        "second lien: 10.10% of market value",
        "par-weighted mid price: 100.00",
        "par-weighted margin: 361.25 bps",
        "par-weighted yield to maturity, values outside -10% to 100% left out: 8.61%",
    )
    assert report.notes == (
        (
            "not checked against the holdings (the parameter names nothing they give): C-08 "
            "Max CCC+ "
            "and below (incl. Unrated & Other); C-10 Min portfolio WAR; C-13 Max equity exposure"
        ),
        (
            "largest holdings matched by name: Aster = Aster Fictional Co (prefix); Dune Sample = "
            "Dune Sample Corp (exact); Birch = Birch Imaginary Inc (prefix); Fern = Fern "
            "Placeholder "
            "SA (ticker); Elm = Elm Invented Ltd (prefix); Cedar = Cedar Example LLC (prefix)"
        ),
        "not checked: C. Top 20 Sectors, Total Issuers, because Other Sectors states no Issuers",
        "not checked: Weighted Average Rating (WAR) (B1 (14.3))",
        pe.BUCKET_RULE,
    )


def test_the_reconciliation_table_puts_each_stated_headline_beside_the_holdings():
    report = validate_export(synth.files(synth.broken("report-not-holdings")), run_date=RUN_DATE)
    # Life: par-weighted (20 x 1552 + 10 x 1767 + 15 x 1096 + 10 x 1644 + 25 x 1917 + 10 x 2191
    # + 10 x 1371) days / 365.25 / 100 = 4.52 years from 31 March 2025.
    assert report.table[:5] == (
        ("total par", "110,000,000", "100,000,000", "10,000,000"),
        ("NAV / market value at mid", "USD 105,000,000", "100,000,000", "5,000,000"),
        ("positions (rows with a readable par: 7 of 7 rows)", "8", "7", "1"),
        ("obligors (by borrower name)", "7", "6", "1"),
        ("sectors (by Index Sector)", "4", "3", "1"),
    )
    # Recomputed figures to the stated places plus two: life 4.5211 against a stated 4.52.
    # The summary states it as `Weighted Average Life (yrs)` = `4.52`: read as 4.52 yrs.
    assert report.table[-4] == ("weighted average life", "4.52", "4.5211 yrs", "0.0011 yrs")
    # The three largest sectors by the holdings, each beside the report's sector section; the
    # third is in Other Sectors, so not listed.
    assert report.table[-3:] == (
        ("largest sector: Software", "39.70%", "39.7000%", "0.0000%"),
        ("2nd largest sector: Healthcare", "35.10%", "35.1000%", "0.0000%"),
        ("3rd largest sector: Chemicals", "not listed", "25.20%", ""),
    )
    lines = report.table_lines()
    assert lines[0] == "Reconciliation, stated against the holdings:"
    assert lines[2].split() == ["total", "par", "110,000,000", "100,000,000", "10,000,000"]


def test_the_table_reads_figures_as_the_real_summary_labels_state_them():
    # `Weighted Average Price` = `100.000` (market value equals par, so 100 at mid),
    # `Weighted Average Life (yrs)` = `4.52` (the unit from the name) and the yield as given on
    # every row, with its percent sign.
    table = validate_export(synth.files(synth.clean()), run_date=RUN_DATE).table
    assert ("weighted average price", "100.000", "100.00000", "0.00000") in table
    assert ("weighted average life", "4.52", "4.5211 yrs", "0.0011 yrs") in table
    assert ("weighted average yield, all rows", "8.61%", "8.6125%", "0.0025%") in table


def test_a_headline_the_summary_omits_is_read_from_a_constraints_row():
    spec = synth.clean()
    spec.exposure = [row for row in spec.exposure if row[:1] != ["2nd Lien"]]
    table = validate_export(synth.files(spec), run_date=RUN_DATE).table
    # Elm, the one second-lien loan: 10m at 101 = 10.1m of 100m; no unsecured loan.
    assert (
        "second lien and unsecured (constraints: SYNTHETIC CP-3C Portfolio Constraints.csv, row 8)",
        "10.10%",
        "10.1000%",
        "0.0000%",
    ) in table


def test_a_sector_limit_with_an_exclusion_in_brackets_is_still_the_largest_sector():
    # Read as an exclusion, C-03 would compare its 39.70% with 0% held in a sector "excluding
    # cash"; read as the largest sector it agrees with Software's 39.70%.
    spec = synth.clean()
    synth._set(spec.constraints, "C-03", 2, "Single sector concentration (excluding cash)")
    assert findings(spec) == []


def test_the_positions_line_states_the_row_total():
    spec = synth.clean()
    spec.holdings[6][-1] = "#N/A N/A"  # row 8: Fern's par
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    assert report.table[2] == (
        "positions (rows with a readable par: 6 of 7 rows; 1 left out)",
        "7",
        "6",
        "1",
    )


def test_an_exclusion_row_is_a_maximum_on_the_sectors_it_lists():
    # The clean export's C-15 (Tobacco, Weapons; no holding in either) passes. Listing Software
    # instead: 20 + 9.8 + 9.9 = 39.7m of 100m against at most 0%.
    spec = synth.clean()
    synth._set(spec.constraints, "C-15", 2, "Excluded sectors (Tobacco, Software)")
    assert findings(spec) == [
        (
            MONITOR,
            "Constraints",
            "row 16",
            (
                "C-15: on the holdings' 39.70% (sectors Tobacco, Software) the limit 0% NAV is "
                "breached; the status says Pass"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 16",
            (
                "C-15: the current value (sectors Tobacco, Software) is stated as 0%; the "
                "holdings give 39.70%, a difference of 39.70%"
            ),
        ),
    ]


def test_a_breach_the_report_hides_is_reported_first():
    spec = synth.broken("hidden-breach")
    synth.BROKEN["subtotals"](spec)
    synth.BROKEN["identifiers"](spec)
    found = findings(spec)
    assert "a breach" in found[0][3]
    kinds = [problem for _, _, _, problem in found]
    first_total = next(i for i, p in enumerate(kinds) if "rows add to" in p)
    first_cell = next(i for i, p in enumerate(kinds) if "FIGI" in p)
    assert 0 < first_total < first_cell


def test_the_same_export_as_sheets_of_one_workbook_gives_the_same_findings():
    clean = validate_export(synth.workbook_files(synth.clean()), run_date=RUN_DATE)
    assert clean.lines() == ("OK: 6 parts, 7 holdings",)
    assert clean.files[0] == (f"{synth.BOOK} [Mandate File]", "mandate")
    as_csv = findings(synth.broken("hidden-breach"))
    report = validate_export(synth.workbook_files(synth.broken("hidden-breach")), run_date=RUN_DATE)
    assert [(i.cell, i.problem) for i in report.issues] == [(c, p) for _, _, c, p in as_csv]
    assert report.issues[0].file == f"{synth.BOOK} [Exposure Report]"


EXPECTED = {
    # Class 1. Par and counts against the holdings (positions are rows with a readable par;
    # sectors by Index Sector); 105 / 110 x 100 = 95.4545...
    "report-not-holdings": [
        (
            REPORT,
            "A. Summary Metrics",
            "row 4",
            (
                "total par is stated as 110,000,000; the holdings give 100,000,000, a difference "
                "of 10,000,000"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 3",
            (
                "NAV is stated as USD 105,000,000; the holdings give 100,000,000, a difference "
                "of 5,000,000"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 5",
            (
                "the number of positions is stated as 8; the holdings give 7, a difference of 1 "
                "(rows with a readable par: 7 of 7 rows)"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 6",
            (
                "the number of obligors is stated as 7; the holdings give 6, a difference of 1 "
                "(by borrower name; 6 tickers)"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 7",
            (
                "the number of sectors is stated as 4; the holdings give 3, a difference of 1 "
                "(by the Index Sector column)"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 8",
            (
                "the weighted average price is stated as 100.000; the stated NAV over the stated "
                "par is 95.455"
            ),
        ),
    ],
    # Class 2. Aster (a group name, matched as a prefix of Aster Fictional Co): 20m at 100 +
    # 10m at 98 = 29.8m of 100m. Ghost matches no borrower and no borrower may be meant: no
    # ticker begins with GHO and no borrower's first word occurs in it.
    "concentration": [
        (
            REPORT,
            "A. Summary Metrics",
            "row 11",
            (
                "the largest issuer's share is stated as Aster (35.00%); the holdings give "
                "29.8000%, a difference of 5.2000% (Aster Fictional Co)"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 13",
            (
                "the ten largest issuers' share is stated as 95.00%; the holdings give "
                "100.0000%, a difference of 5.0000%"
            ),
        ),
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 36",
            (
                "Aster: its market value is stated as 35,000,000; the holdings give 29,800,000, "
                "a difference of 5,200,000"
            ),
        ),
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 36",
            (
                "Aster: its share is stated as 35.00%; the holdings give 29.8000%, a difference "
                "of 5.2000%"
            ),
        ),
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 36",
            "Aster: its number of positions is stated as 3; the holdings give 2, a difference of 1",
        ),
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 42",
            (
                "no borrower matches Ghost by exact name, ticker or prefix (no possible borrower "
                "by ticker letters or name word); listed among the largest holdings"
            ),
        ),
    ],
    # Class 3, first because it is a breach: Software 20 + 9.8 + 9.9 = 39.7m against 35%.
    "hidden-breach": [
        (
            REPORT,
            "C. Top 20 Sectors",
            "row 28",
            (
                "Software: the holdings give 39.70% against the limit ≤ 35.0% NAV, a breach; the "
                "report states 34.70% and status Pass"
            ),
        ),
        (
            REPORT,
            "C. Top 20 Sectors",
            "row 28",
            (
                "Software: its share is stated as 34.70%; the holdings give 39.7000%, a "
                "difference of 5.0000%"
            ),
        ),
        (
            REPORT,
            "C. Top 20 Sectors",
            "row 29",
            (
                "Healthcare: its share is stated as 40.10%; the holdings give 35.1000%, a "
                "difference of 5.0000%"
            ),
        ),
    ],
    # Class 4. Ratings 100.01 against 100.00 is rounding; issuers 2 + 3 + 1 = 6, not 7. Sectors:
    # 39.70 + 35.10 + Other 25.20 = 100.00 against 99.90, over 4 x 0.005; the sector Total's
    # issuer count is not checked (Other Sectors states none).
    "subtotals": [
        (
            REPORT,
            "B. Rating Distribution",
            "row 24",
            "Total states Issuers 7; its 3 rows add to 6, a difference of 1",
        ),
        (
            REPORT,
            "C. Top 20 Sectors",
            "row 32",
            (
                "Total states % NAV 99.90%; its 3 rows add to 100.00, a difference of 0.10, more "
                "than their rounding (0.020)"
            ),
        ),
    ],
    # Class 5. Margin 36125 / 100 = 361.25; yield 861.25 / 100 = 8.6125; second lien 10.1m;
    # shown to the stated places plus two.
    "summary-metrics": [
        (
            REPORT,
            "A. Summary Metrics",
            "row 15",
            (
                "the second-lien share is stated as 12.00%; the holdings give 10.1000%, a "
                "difference of 1.9000%"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 8",
            (
                "the weighted average price is stated as 101.00; the holdings give 100.0000, a "
                "difference of 1.0000"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 9",
            (
                "the weighted average margin is stated as 375 bps; the holdings give 361.25, a "
                "difference of 13.75"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 10",
            (
                "the weighted average yield to maturity (all rows, as given) is stated as 3.20%; "
                "the holdings give 8.6125%, a difference of 5.4125%"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 8",
            (
                "the weighted average price is stated as 101.00; the stated NAV over the stated "
                "par is 100.000"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 10",
            (
                "the weighted average yield to maturity is stated as 3.20%, below the stated "
                "weighted average margin of 375 bps over the base rate"
            ),
        ),
    ],
    # Class 6. Tranche cells are an amount then text ('$40,000,000 — SOFR + 130bps'): Class
    # A-1 at 20m, so 20 + 15 + 10 + 8 + 7 + 5 + 15 = 80m against a stated 90m; 90m / 100m = 90%.
    "capital-structure": [
        (
            synth.MANDATE,
            "Mandate",
            "row 11",
            "the capital structure total $90,000,000 is not its 7 tranches' sum 80,000,000",
        ),
        (
            synth.MANDATE,
            "Mandate",
            "row 11",
            (
                "the capital structure total $90,000,000 is 90.00% of the collateral NAV "
                "100,000,000, outside 95% to 105%: the tranches and the collateral do not balance"
            ),
        ),
    ],
    # Class 7. Three maturities 100 years early (36,525 days each): life 4.5211 - 45 = -40.4789
    # as given, 4.52 read as 20xx (not applied); the WAL constraint and the buckets the same way.
    "century-dates": [
        (
            MONITOR,
            "Constraints",
            "row 12",
            (
                "C-11: the current value (weighted average life) is stated as 4.52 yrs; the "
                "holdings give -40.4789 yrs, a difference of 44.9989 yrs; with the 3 maturities "
                "before 1950 read as 20xx it would be 4.52 yrs (not applied)"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 17",
            (
                "the weighted average life is stated as 4.52; the holdings give -40.4789 "
                "yrs, a difference of 44.9989 yrs; with the 3 maturities before 1950 read as "
                "20xx it would be 4.52 yrs (not applied)"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 46",
            (
                "maturity bucket 2028: its share is stated as 25.20%; the holdings give "
                "10.2000%, a difference of 15.0000%; with the maturities before 1950 read as "
                "20xx it would be 25.20% (not applied)"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 46",
            (
                "maturity bucket 2028: its market value is stated as 25,200,000; the holdings "
                "give 10,200,000, a difference of 15,000,000; with the maturities before 1950 "
                "read as 20xx it would be 25,200,000 (not applied)"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 47",
            (
                "maturity bucket 2029: its share is stated as 29.90%; the holdings give 9.9000%, "
                "a difference of 20.0000%; with the maturities before 1950 read as 20xx it would "
                "be 29.90% (not applied)"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 47",
            (
                "maturity bucket 2029: its market value is stated as 29,900,000; the holdings "
                "give 9,900,000, a difference of 20,000,000; with the maturities before 1950 "
                "read as 20xx it would be 29,900,000 (not applied)"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 48",
            (
                "maturity bucket 2030: its share is stated as 34.80%; the holdings give "
                "25.0000%, a difference of 9.8000%; with the maturities before 1950 read as 20xx "
                "it would be 34.80% (not applied)"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 48",
            (
                "maturity bucket 2030: its market value is stated as 34,800,000; the holdings "
                "give 25,000,000, a difference of 9,800,000; with the maturities before 1950 "
                "read as 20xx it would be 34,800,000 (not applied)"
            ),
        ),
        (
            BOOK,
            "Holdings",
            "Maturity",
            "3 of 7 maturities fall in 1928 to 1930 (rows 2, 3, 4): two-digit years read as 19xx",
        ),
        (
            BOOK,
            "Market Data",
            "Maturity",
            "1 of 3 maturities falls in 1931 (row 2): two-digit years read as 19xx",
        ),
    ],
    # Class 8. As given, with row 3's -246.5 on 10m, the yield is (776.25 - 2,465) / 100 =
    # -16.8875; without it, 776.25 / 90 = 8.625, which also misses 8.61.
    "impossible-values": [
        (
            REPORT,
            "A. Summary Metrics",
            "row 10",
            (
                "the weighted average yield to maturity (all rows, as given) is stated as 8.61%; "
                "the holdings give -16.8875%, a difference of 25.4975%; without the values "
                "outside -10% to 100% it would be 8.62% (not applied)"
            ),
        ),
        (
            BOOK,
            "Holdings",
            "Mid YTM",
            (
                "Mid YTM lies outside -10% to 100% on row 3 (-246.5%); with them the "
                "par-weighted yield is -16.89%, without them 8.62%"
            ),
        ),
        (
            BOOK,
            "Holdings",
            "Mid 3Y DM",
            "Mid 3Y DM lies outside -1000 bps to 10000 bps on row 4 (27085 bps)",
        ),
    ],
    # Class 9. WR / NR reads Birch (15m) as unrated: the unrated limit of 5% is breached on the
    # holdings while the monitor says 0.00% and Pass (first); BB keeps Fern alone.
    "vendor-tokens": [
        (
            MONITOR,
            "Constraints",
            "row 10",
            (
                "C-09: on the holdings' 15.00% (unrated) the limit ≤ 5.0% NAV is breached; the "
                "status says Pass"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 10",
            (
                "C-09: the current value (unrated) is stated as 0.00%; the holdings give "
                "15.0000%, a difference of 15.0000%"
            ),
        ),
        (
            REPORT,
            "B. Rating Distribution",
            "row 21",
            (
                "rating bucket BB (BB): its share is stated as 25.20%; the holdings give "
                "10.2000%, a difference of 15.0000%"
            ),
        ),
        (
            REPORT,
            "B. Rating Distribution",
            "row 21",
            (
                "rating bucket BB (BB): its issuer count is stated as 2; the holdings give 1, a "
                "difference of 1"
            ),
        ),
        (
            REPORT,
            "B. Rating Distribution",
            "rows",
            "the report lists no Unrated row; the holdings put 15.00% (1 issuer) there",
        ),
        (
            BOOK,
            "Holdings",
            "Δ 1M",
            (
                "Δ 1M holds a vendor error token such as #N/A N/A on row 5; read as missing, "
                "never as zero"
            ),
        ),
        (
            BOOK,
            "Holdings",
            "Mid 3Y DM",
            (
                "Mid 3Y DM holds a vendor error token such as #N/A N/A on row 6; read as "
                "missing, never as zero"
            ),
        ),
        (BOOK, "Holdings", "Ratings", "Ratings holds a vendor error token for an agency on row 2"),
    ],
    # Class 10.
    "identifiers": [
        (BOOK, "Holdings", "FIGI", "1 FIGI is not 12 capital letters and digits (row 4)"),
        (
            BOOK,
            "Holdings",
            "FIGI",
            "FIGI BBG00SYN0004 is used on rows 5, 6, for different borrowers",
        ),
        (
            BOOK,
            "Holdings",
            "Ticker",
            (
                "ticker ASTR names 2 borrowers: Aster Fictional Co (row 2); Fern Placeholder SA "
                "(row 8)"
            ),
        ),
        (
            BOOK,
            "Market Data",
            "Borrower Name",
            "borrower name 'Hazel Spec\\ufffdmen Corp' on row 3 holds damaged characters",
        ),
        (BOOK, "Market Data", "Ranking", "Ranking on row 4 holds a rating, 'B1 / B'"),
        (
            BOOK,
            "Holdings",
            "rows",
            "rows below the header with only empty cells: 3 (rows 9, 10, 11)",
        ),
    ],
    # Class 12, in the monitor only, so it now also differs from the second constraints file.
    "units": [
        (
            MONITOR,
            "Constraints",
            "row 3",
            (
                "Aggregate top 10 issuers: limit is ≤ 100.0% NAV in SYNTHETIC CP-3C Portfolio "
                "Constraints.csv (row 3) and max 40 percent here"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 4",
            (
                "Max single sector (largest: Software): current is 39.70% in SYNTHETIC CP-3C "
                "Portfolio Constraints.csv (row 4) and 10.10 here"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 2",
            "C-01 current '~29.8%' is approximate; it is not read as an exact figure",
        ),
        (
            MONITOR,
            "Constraints",
            "row 3",
            "C-02 limit 'max 40 percent' cannot be read as a figure with its unit; not coerced",
        ),
        (
            MONITOR,
            "Constraints",
            "row 4",
            "C-03: current value '10.10' has no unit; the limit '≤ 40.0% NAV' is in % NAV",
        ),
    ],
    # A bid above its ask (the mid, 99, does not move).
    "crossed-quote": [
        (BOOK, "Holdings", "Bid", "the bid is above the ask on row 5 (row 5: bid 99.5, ask 98.5)"),
    ],
    # 25,000,000 par in a 20 million tranche.
    "above-tranche": [
        (
            BOOK,
            "Holdings",
            "Holdings (par)",
            "row 6 holds par 25,000,000 of a tranche of 20 million",
        ),
    ],
    # The reverse of a ticker naming two borrowers.
    "borrower-two-tickers": [
        (
            BOOK,
            "Holdings",
            "Ticker",
            "borrower Aster Fictional Co has 2 tickers: ASTR (row 2); ASTR2 (row 3)",
        ),
    ],
    # On Market Data, so no recomputed figure moves.
    "wrong-kind": [
        (BOOK, "Market Data", "Ratings", "Ratings on row 2 holds a ranking, '1st Lien'"),
        (BOOK, "Market Data", "Loan Name", "Loan Name on row 3 holds a FIGI, 'BBG00SYN0102'"),
    ],
    # Moody's B2/B2/B3/B1 -> B (Aster, Cedar, Dune: 64.70, 3); Ba3/Ba2 -> BB (25.20, 2).
    "rating-buckets": [
        (
            REPORT,
            "B. Rating Distribution",
            "row 21",
            (
                "rating bucket BB (BB): its share is stated as 30.20%; the holdings give "
                "25.2000%, a difference of 5.0000%"
            ),
        ),
        (
            REPORT,
            "B. Rating Distribution",
            "row 21",
            (
                "rating bucket BB (BB): its issuer count is stated as 3; the holdings give 2, a "
                "difference of 1"
            ),
        ),
        (
            REPORT,
            "B. Rating Distribution",
            "row 22",
            (
                "rating bucket B (B): its share is stated as 59.70%; the holdings give 64.7000%, "
                "a difference of 5.0000%"
            ),
        ),
        (
            REPORT,
            "B. Rating Distribution",
            "row 22",
            (
                "rating bucket B (B): its issuer count is stated as 2; the holdings give 3, a "
                "difference of 1"
            ),
        ),
    ],
    # 2028: Birch 15 + Fern 10.2 = 25.2m; 2029: Aster 20 + Cedar 9.9 = 29.9m.
    "maturity-buckets": [
        (
            REPORT,
            "E. Maturity Profile",
            "row 46",
            (
                "maturity bucket 2028: its share is stated as 30.20%; the holdings give "
                "25.2000%, a difference of 5.0000%"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 46",
            (
                "maturity bucket 2028: its market value is stated as 30,200,000; the holdings "
                "give 25,200,000, a difference of 5,000,000"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 47",
            (
                "maturity bucket 2029: its share is stated as 24.90%; the holdings give "
                "29.9000%, a difference of 5.0000%"
            ),
        ),
        (
            REPORT,
            "E. Maturity Profile",
            "row 47",
            (
                "maturity bucket 2029: its market value is stated as 24,900,000; the holdings "
                "give 29,900,000, a difference of 5,000,000"
            ),
        ),
    ],
    # First lien (leading 1L): 100 - 10.1 (Elm, 2L) = 89.9m.
    "lien-split": [
        (
            REPORT,
            "A. Summary Metrics",
            "row 14",
            (
                "the first-lien share is stated as 85.00%; the holdings give 89.9000%, a "
                "difference of 4.9000%"
            ),
        ),
    ],
    # The fund names Dune as largest issuer (Aster is, 29.80%) and Chemicals as second largest
    # sector (Healthcare is, 35.10%); the named sector's own share is compared: 25.20 vs 35.10.
    "named-largest": [
        (
            MONITOR,
            "Constraints",
            "row 2",
            (
                "C-01: names Dune Sample (Dune Sample Corp, by exact) as the largest issuer; in "
                "the holdings it is Aster Fictional Co (29.80%)"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 5",
            (
                "C-04: names Chemicals as the 2nd largest sector; in the holdings it is "
                "Healthcare (35.10%)"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 5",
            (
                "C-04: the current value (sector Chemicals) is stated as 35.10%; the holdings "
                "give 25.2000%, a difference of 9.9000%"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 11",
            (
                "the largest issuer's share is stated as Dune Sample (25.00%); the holdings give "
                "29.8000%, a difference of 4.8000% (Aster Fictional Co)"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 11",
            (
                "the summary names Dune Sample (Dune Sample Corp, by exact) as the largest "
                "issuer; in the holdings it is Aster Fictional Co (29.80%)"
            ),
        ),
    ],
    # The second constraints file states 12.10% for the 2nd-lien row; the monitor 10.10%.
    "constraint-files-differ": [
        (
            FIT,
            "Constraints",
            "row 8",
            (
                "Max 2nd Lien / Unsecured: the current value (second lien and unsecured) is "
                "stated as 12.10%; the holdings give 10.1000%, a difference of 2.0000%"
            ),
        ),
        (
            FIT,
            "Constraints",
            "row 8",
            (
                "Max 2nd Lien / Unsecured: headroom 4.90% is not the limit ≤ 15.0% NAV less the "
                "current value 12.10% (2.90)"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 8",
            (
                "Max 2nd Lien / Unsecured: current is 12.10% in SYNTHETIC CP-3C Portfolio "
                "Constraints.csv (row 8) and 10.10% here"
            ),
        ),
    ],
    # Cedar's position held by 'Aster Sample LLC': 'Aster' matches two borrowers (a note, not
    # compared) and 'Cedar' matches none (a finding); its ticker CEDR begins with CED, so Aster
    # Sample LLC is named as possible and not compared.
    "ambiguous-name": [
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 41",
            (
                "no borrower matches Cedar by exact name, ticker or prefix (possible, not "
                "compared: Aster Sample LLC (ticker CEDR begins with the same three letters; "
                # 10,000,000 par at mid (98.5 + 99.5) / 2 = 99.0, of 100,000,000 held
                "the holdings give it 9,900,000, 9.90% in 1 position)); "
                "listed among the largest holdings"
            ),
        ),
    ],
    # Birch's Ranking 'Sr. Secd' has no lien token: not classified, so first lien is
    # 89.9 - 15 = 74.9%, and the 85% minimum is breached on the holdings while both files say Pass.
    # Three listed names no borrower matches by exact name, ticker or prefix, each with what may be
    # meant: Birch's ticker BRCH begins with BRC; Dune, Dune Sample Corp's first word, is inside
    # Sanddune; nothing points from Quill Holdings to a borrower. None is compared.
    "brand-names": [
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 37",
            (
                "no borrower matches Sanddune Health by exact name, ticker or prefix (possible, "
                "not compared: Dune Sample Corp (Dune of the borrower's name occurs in the listed "
                # 25,000,000 par at mid 100.0, of 100,000,000 held
                "name; the holdings give it 25,000,000, 25.00% in 1 position)); "
                "listed among the largest holdings"
            ),
        ),
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 38",
            (
                "no borrower matches Brcknell Group by exact name, ticker or prefix (possible, "
                "not compared: Birch Imaginary Inc (ticker BRCH begins with the same three "
                # 15,000,000 par at mid 100.0, of 100,000,000 held
                "letters; the holdings give it 15,000,000, 15.00% in 1 position)); "
                "listed among the largest holdings"
            ),
        ),
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 39",
            (
                "no borrower matches Quill Holdings by exact name, ticker or prefix (no possible "
                "borrower by ticker letters or name word); listed among the largest holdings"
            ),
        ),
    ],
    "unclassified-lien": [
        (
            FIT,
            "Constraints",
            "row 7",
            (
                "Min 1st Lien / Senior Secured: on the holdings' 74.90% (first lien) the limit ≥ "
                "85.0% NAV is breached; the status says Pass"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 7",
            (
                "C-06: on the holdings' 74.90% (first lien) the limit ≥ 85.0% NAV is breached; "
                "the status says Pass"
            ),
        ),
        (
            FIT,
            "Constraints",
            "row 7",
            (
                "Min 1st Lien / Senior Secured: the current value (first lien) is stated as "
                "89.90%; the holdings give 74.9000%, a difference of 15.0000%"
            ),
        ),
        (
            MONITOR,
            "Constraints",
            "row 7",
            (
                "C-06: the current value (first lien) is stated as 89.90%; the holdings give "
                "74.9000%, a difference of 15.0000%"
            ),
        ),
        (
            REPORT,
            "A. Summary Metrics",
            "row 14",
            (
                "the first-lien share is stated as 89.90%; the holdings give 74.9000%, a "
                "difference of 15.0000%"
            ),
        ),
        (
            BOOK,
            "Holdings",
            "Ranking",
            (
                "Ranking states no lien (1L, 2L, first, second, unsecured) on row 4; not "
                "classified, and not counted as first lien"
            ),
        ),
    ],
}


def test_every_class_but_the_unpriced_one_has_its_expected_findings():
    assert set(EXPECTED) == set(synth.BROKEN) - {"unpriced-position"}


@pytest.mark.parametrize("kind", sorted(EXPECTED))
def test_each_defect_class_is_found_where_it_is(kind):
    assert findings(synth.broken(kind)) == EXPECTED[kind]


def test_a_metric_in_another_unit_is_not_checked_as_the_metric_it_sounds_like():
    spec = synth.clean()
    spec.exposure.insert(13, ["Sector Concentration (Top 1)", "39.70%", ""])
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    assert report.ok
    assert "not checked: Sector Concentration (Top 1) (39.70%)" in report.notes


def test_withdrawn_ratings_and_watch_flags_are_notes_not_defects():
    report = validate_export(synth.files(synth.broken("vendor-tokens")), run_date=RUN_DATE)
    assert report.notes[:2] == (
        "Holdings: ratings withdrawn or not rated (WR, NR) on row 4; read as unrated",
        "Holdings: ratings with a watch flag (*+, *-) on row 5; read without the flag",
    )


def test_an_unpriced_position_is_missing_from_value_never_valued_at_zero_price():
    found = findings(synth.broken("unpriced-position"))
    # Fern (10m par) has no price: value 100 - 10.2 = 89.8m; Aster 29.8 / 89.8 = 33.18%.
    assert (
        BOOK,
        "Holdings",
        "Bid",
        (
            "Bid holds a vendor error token such as #N/A N/A on row 8; read as missing, never as "
            "zero; par affected 10,000,000"
        ),
    ) in found
    assert (
        REPORT,
        "A. Summary Metrics",
        "row 3",
        (
            "NAV is stated as USD 100,000,000; the holdings give 89,800,000, a difference of "
            "10,200,000; it leaves out 1 position with no price"
        ),
    ) in found
    # On the holdings' figures the issuer limit of 30% is breached; the monitor says Watch.
    assert (
        MONITOR,
        "Constraints",
        "row 2",
        (
            "C-01: on the holdings' 33.18% (largest issuer (Aster Fictional Co)) the limit "
            "≤ 30.0% NAV is breached; the status says Watch"
        ),
    ) in found


@pytest.mark.parametrize(
    ("run_date", "word"),
    [(date(2025, 4, 30), None), (date(2025, 5, 1), "stale"), (date(2025, 3, 30), "after")],
)
def test_the_exports_dates_against_the_run_date(run_date, word):
    found = findings(synth.clean(), run_date)
    if word is None:  # 30 days
        assert found == []
        return
    files = [f for f, sheet, _, problem in found if sheet == "dates" and word in problem]
    assert files == [synth.MANDATE, MONITOR]


def test_without_a_holdings_sheet_nothing_stated_can_be_verified():
    files = synth.files(synth.clean())
    del files[BOOK]
    report = validate_export(files, run_date=RUN_DATE)
    assert (report.issues[0].problem, report.issues[0].fix) == (
        "no holdings sheet is among the files",
        "add the holdings sheet: without it no stated figure can be verified",
    )


def test_the_self_check_takes_a_folder_and_prints_the_table_first(tmp_path, capsys):
    folder = tmp_path / "export"
    folder.mkdir()
    for name, raw in synth.files(synth.clean()).items():
        (folder / name).write_bytes(raw)
    (folder / "~$SYNTHETIC Holdings.xlsx").write_bytes(b"lock")  # Office's lock file: skipped
    assert (
        self_check(["validate-input", "portfolio-exports", str(folder), "--as-of", "2025-03-31"])
        == 0
    )
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Reconciliation, stated against the holdings:"
    assert out[-1] == "OK: 6 parts, 7 holdings"
    paths = sorted(str(p) for p in folder.iterdir() if not p.name.startswith("~$"))
    (tmp_path / "notes.csv").write_text("a,b\n1,2\n")
    assert (
        self_check(["validate-input", "portfolio-export", *paths, str(tmp_path / "notes.csv")]) == 1
    )
    assert "not recognised as the mandate" in capsys.readouterr().out
    assert self_check(["validate-input", "portfolio-exports", *paths, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["recomputed"][0].startswith("positions with a par")
    with pytest.raises(SystemExit) as stopped:
        self_check(["validate-input", "portfolio", *paths[:2]])
    assert stopped.value.code == 2


# --- The launcher --------------------------------------------------------------------------------


def launch(tmp_path, pathway: str, spec: synth.Spec | None, *, declared: bool = True):
    context = context_file(tmp_path, pathway)
    data = json.loads(context.read_text())
    data["attachments"]["portfolio_workbook"] = declared
    context.write_text(json.dumps(data))
    folder = issuer_folder(tmp_path)
    for name, raw in (synth.files(spec) if spec is not None else {}).items():
        (folder / name).write_bytes(raw)
    prepared = prepare(context, folder, tmp_path / "run", config="sol-medium", cap="20")
    texts = {
        module: (prepared.directory / pin.path).read_text()
        for module, pin in prepared.plan.instructions.items()
    }
    return prepared, texts, {item["id"]: item for item in prepared.expectations}


def test_a_full_assessment_with_a_clean_export_tells_cp0_cp3_and_cp6_what_the_holdings_give(
    tmp_path,
):
    prepared, texts, items = launch(tmp_path, "credit_snapshot", synth.clean())
    told = [m for m, text in texts.items() if "Portfolio export:" in text]
    assert told == ["CP-0", "CP-3", "CP-6"]
    for module in told:
        assert "The export passes every check." in texts[module]
        assert (
            "- total par: stated 100,000,000; holdings 100,000,000; difference 0" in texts[module]
        )
        assert "- largest borrower: Aster Fictional Co, 29.80% of market value" in texts[module]
        assert f"`{synth.HOLDINGS} [Holdings]` (holdings)" in texts[module]
    assert not [i for i in items if "portfolio" in i]
    assert "Portfolio: " in _readiness(prepared, "sol-medium")


def test_a_full_assessment_with_a_hidden_breach_lists_it_and_is_limited(tmp_path):
    _, texts, items = launch(tmp_path, "credit_snapshot", synth.broken("hidden-breach"))
    told = texts["CP-6"].split("Portfolio export:")[1]
    assert "The export fails 3 checks, listed below as file, part and row" in told
    assert (
        f"- {REPORT}, C. Top 20 Sectors, row 28: Software: the holdings give 39.70% against the "
        "limit ≤ 35.0% NAV, a breach; the report states 34.70% and status Pass"
    ) in told
    assert items["CP-6:portfolio-workbook-fails-checks"]["outcome"] == "limited"


@pytest.mark.parametrize("pathway", ["relative_value", "lite_credit_assessment"])
def test_other_pathways_leave_an_export_an_ordinary_source(tmp_path, pathway):
    prepared, texts, items = launch(tmp_path, pathway, synth.broken("hidden-breach"))
    assert not [m for m, text in texts.items() if "Portfolio export:" in text]
    assert not [i for i in items if "portfolio" in i]
    assert REPORT in prepared.plan.sources


# --- The real layout's facts, one by one (SYNTHETIC values) --------------------------------------


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("$280,000,000 — SOFR + 130bps", Decimal(280000000)),  # an amount, then a note
        ("$45,000,000", Decimal(45000000)),  # the equity row: a bare amount
        ("USD 12,500,000 – SOFR + 650bps", Decimal(12500000)),
        ("SOFR + 130bps", None),  # no leading amount
    ],
)
def test_a_capital_structure_cell_is_read_by_its_leading_amount(text, amount):
    found = pe.leading_amount(text)
    assert (found.value if found is not None else None) == amount


def test_a_limit_without_a_sign_takes_its_direction_from_the_parameter():
    zero = quantity("0% NAV")
    assert zero == Quantity(Decimal(0), "% NAV")
    assert pe._with_direction(zero, "Max equity exposure").operator == "<="
    assert pe._with_direction(zero, "Min number of obligors").operator == ">="
    # An exclusion is a maximum, and a zero limit with no direction word is "at most 0%".
    assert pe._with_direction(zero, "Excluded sectors (Tobacco, Weapons)").operator == "<="
    assert pe._with_direction(zero, "Prohibited instruments").operator == "<="
    assert pe._with_direction(zero, "Equity exposure").operator == "<="
    five = quantity("5% NAV")
    assert five is not None
    assert pe._with_direction(five, "Excluded sectors (Tobacco)").operator == "<="
    assert pe._with_direction(five, "Equity exposure").operator == ""
    # An exclusion inside the brackets does not make a minimum a maximum.
    assert pe._with_direction(five, "Min first lien (excluding cash)").operator == ">="


def test_the_second_constraints_layout_is_recognised():
    header = list(synth.FIT_HEADER)  # Limit / Guideline, Current Exposure; no ID or dates
    assert pe.is_constraints([header])
    assert not pe.is_constraints([["Constraint Category", "Parameter", "Status"]])


@pytest.mark.parametrize(
    ("ranking", "kind"),
    [
        ("1L Gtd Sr. Secd", "first"),
        ("1L Sr. Secd", "first"),
        ("2L Secd", "second"),
        ("2L Otd Secd", "second"),
        ("Second Lien", "second"),
        ("Sr Unsecd", "unsecured"),
        ("Sr. Secd", "unclassified"),  # no lien token: reported, not counted as first lien
    ],
)
def test_the_lien_is_the_rankings_leading_token(ranking, kind):
    holding = pe.Holding(2, "Holdings", {"ranking": ranking}, {})
    assert pe.lien(holding) == kind


def _borrowers(*rows: tuple[str, str]) -> pe.Recomputed:
    found = pe.Recomputed()
    for name, ticker in rows:
        key = pe.folded(name)
        found.names[key] = name
        found.borrowers[key] = []
        found.tickers_of[key] = {ticker}
    return found


@pytest.mark.parametrize(
    ("name", "how", "matched"),
    [
        ("Dune Sample Corp.", "exact", ["dune sample corp"]),  # punctuation and suffix ignored
        ("dune sample", "exact", ["dune sample corp"]),
        ("ASTR", "ticker", ["aster fictional co"]),
        ("Aster", "prefix", ["aster fictional co", "aster sample llc"]),  # ambiguous: two
        ("Aster Fictional", "exact", ["aster fictional co"]),  # "Co" is a legal suffix
        ("Fictional", "", []),  # a word inside a name is not a prefix: no match
        ("Ghost", "", []),
    ],
)
def test_a_report_name_is_matched_to_a_borrower_on_a_stated_basis(name, how, matched):
    found = _borrowers(
        ("Aster Fictional Co", "ASTR"), ("Aster Sample LLC", "ASTS"), ("Dune Sample Corp", "DUNE")
    )
    assert pe.match_issuer(name, found) == (how, matched)


def test_the_top_ten_total_row_is_read_as_a_total_from_the_issuer_column():
    spec = synth.clean()
    total = next(row for row in spec.exposure if len(row) > 1 and row[1] == "Top 10 Total")
    total[5] = "99,000,000"  # the rows add to 100,000,000
    assert findings(spec) == [
        (
            REPORT,
            "D. Top 10 Holdings",
            "row 42",
            (
                "Top 10 Total states MV ($) 99,000,000; its 6 rows add to 100000000, a "
                "difference of "
                "1000000, more than their rounding (3.5)"
            ),
        )
    ]


def test_not_applicable_cells_and_info_rows_are_not_defects():
    report = validate_export(synth.files(synth.clean()), run_date=RUN_DATE)
    # C-13 has headroom "—" and C-14 is Info only with breach type and headroom "—".
    assert report.ok


# --- The holdings as a CSV file ------------------------------------------------------------------


def test_the_owners_pack_header_gives_each_field_its_own_column():
    # Columns counted from 0: Ticker 0, Borrower Name 1, Index Sector 2, Sub Sector 3, Loan Name
    # 4, FIGI 5, Ranking 6, Ratings 7, Size 8, Margin 9, Maturity 10, Bid 11, Ask 12, Δ 1M 13,
    # Δ YTD 14, Mid YTM 15, Mid 3Y DM 16, Holdings 17, Position ID 18, Currency 19, Mid Price
    # (per 100 par) 20, Mid Market Value 21, Share of Priced MV 22, Rating Bucket 23, Lien 24.
    header = [pe.Cell(text) for text in pack.PACK_HEADER]
    assert pe.holdings_header([(1, header)]) == (
        1,
        {
            "ticker": 0,
            "borrower": 1,
            "sector": 2,  # Index Sector, not Sub Sector
            "loan": 4,
            "figi": 5,
            "ranking": 6,  # not Lien
            "ratings": 7,  # not Rating Bucket
            "margin": 9,
            "maturity": 10,
            "bid": 11,
            "ask": 12,
            "ytm": 15,
            "dm": 16,  # Mid 3Y DM
            "size": 8,
            "change_1m": 13,
            "change_ytd": 14,
            "par": 17,  # Holdings, not Position ID or Mid Price (per 100 par)
        },
    )


def test_a_pack_of_three_csv_files_is_recognised_with_its_holdings():
    files = pack.pack_files()
    assert pe.recognise(files) == {
        pack.PACK_CONSTRAINTS: "constraints",
        pack.PACK_HOLDINGS: "holdings",
        pack.PACK_MANDATE: "mandate",
    }
    assert [(part.file, part.sheet, part.role) for part in pe.parts(files)] == [
        (pack.PACK_CONSTRAINTS, None, "constraints"),
        (pack.PACK_HOLDINGS, None, "holdings"),
        (pack.PACK_MANDATE, None, "mandate"),
    ]


def test_a_holdings_csv_is_read_as_the_holdings_sheet_is():
    export = pe.read_export(pack.pack_files())
    assert export.book == pack.PACK_HOLDINGS
    assert [holding.row for holding in export.holdings] == [2, 3, 4, 5, 6, 7, 8]
    assert {holding.sheet for holding in export.holdings} == {"Holdings"}
    pe.type_rows(export.holdings)
    second, elm, fern = export.holdings[1], export.holdings[5], export.holdings[6]
    assert second.text["ratings"] == "B2 / B"
    assert second.text["sector"] == "Software"
    assert second.numbers["par"] == Decimal("1234567.89")
    assert export.holdings[0].numbers["par"] == Decimal("2000000.00")  # written 2,000,000.00
    assert second.numbers["dm"] == Decimal(400)
    assert second.maturity == date(2030, 1, 31)
    assert "bid" not in elm.numbers  # #N/A N/A: missing
    assert elm.numbers["par"] == Decimal(750000)
    assert fern.numbers["par"] == Decimal(0)  # 0 is zero
    assert fern.numbers["bid"] == Decimal(0)


def test_the_clean_export_with_its_holdings_as_a_csv_file_passes_with_the_same_figures():
    report = validate_export(synth.csv_files(synth.clean()), run_date=RUN_DATE)
    # Mandate, two constraints files, exposure report and the holdings CSV; a CSV has no Market
    # Data sheet. The holdings' figures are those of the workbook (the first test of this file).
    assert report.lines() == ("OK: 5 parts, 7 holdings",)
    assert [role for _, role in report.files] == [
        *("mandate", "constraints", "constraints", "exposure", "holdings")
    ]
    assert report.recomputed[:4] == (
        "positions with a par: 7; par 100,000,000",
        "market value at mid of the 7 priced positions: 100,000,000",
        "borrowers: 6; tickers: 6; sectors: 3",
        "largest borrower: Aster Fictional Co, 29.80% of market value",
    )


def test_a_holdings_csv_has_the_holdings_sheets_findings_under_its_own_file_name():
    spec = synth.broken("identifiers")
    found = [
        (i.file, i.sheet, i.cell, i.problem)
        for i in validate_export(synth.csv_files(spec), run_date=RUN_DATE).issues
    ]
    assert (
        synth.HOLDINGS_CSV,
        "Holdings",
        "rows",
        "rows below the header with only empty cells: 3 (rows 9, 10, 11)",
    ) in found
    assert {file for file, *_ in found} == {synth.HOLDINGS_CSV}


def test_the_self_check_no_longer_calls_a_holdings_csv_unrecognised(tmp_path):
    for name, raw in pack.pack_files().items():
        (tmp_path / name).write_bytes(raw)
    report = pe.validate_export_paths(sorted(tmp_path.iterdir()), run_date=date(2026, 11, 1))
    assert not [i for i in report.issues if i.problem.startswith("not recognised")]
    # Par 2,000,000 + 1,234,567.89 + 500,000 + 1,000,000 + 500,000 + 750,000 + 0; at mid the
    # second loan is 1,234,567.89 x 0.98 = 1,209,876.53 and the unpriced 750,000 is left out.
    assert report.recomputed[:2] == (
        "positions with a par: 7; par 5,984,567.89",
        "market value at mid of the 6 priced positions: 5,209,876.53",
    )
    assert report.rows == 7


@pytest.mark.parametrize(
    "rows",
    [
        # A borrower and a par only in a data row: the first row is the header.
        [["Note", "Value", "a", "b", "c"], ["Borrower Name", "Holdings", "x", "y", "z"]],
        # A header with a borrower but no par column.
        [["Ticker", "Borrower Name", "Index Sector", "Bid", "Ask"], ["A", "B", "C", "1", "2"]],
        # Fewer than five header cells.
        [["Borrower Name", "Holdings"], ["Aster Fictional Co", "1"]],
    ],
)
def test_a_csv_is_the_holdings_only_by_its_first_rows_borrower_and_par_columns(rows):
    assert not pe.is_holdings(rows)
    assert pe.recognise({"other.csv": pack.csv_bytes(rows)}) == {}


def test_a_mandate_constraints_or_exposure_csv_keeps_its_role():
    # The exposure report's holdings section has an Issuer and a `# Positions` column; it stays
    # the exposure report.
    roles = pe.recognise(synth.csv_files(synth.clean()))
    assert roles == {
        synth.MANDATE: "mandate",
        synth.CONSTRAINTS: "constraints",
        synth.FIT_CONSTRAINTS: "constraints",
        synth.EXPOSURE: "exposure",
        synth.HOLDINGS_CSV: "holdings",
    }


def test_a_percent_cell_of_a_workbook_is_marked_so_its_fraction_is_not_read_as_a_percentage():
    rows = pe.sheet_rows(pack.workbook_bytes(pack.BONDS), "Portfolio Holdings")
    assert rows is not None
    by_number = dict(rows)
    assert by_number[4][0] == pe.Cell("0.625", numeric=True, percent_format=True)
    assert by_number[4][5] == pe.Cell("5000000", numeric=True)
    assert by_number[2][1].date_format
    assert not by_number[2][1].percent_format


# --- Reading a workbook: once, narrow rows, its date system, its formulas ------------------------


def _counted(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Each full parse of a workbook (`xlsx_content`) adds one to the list."""
    calls: list[int] = []
    parse = pe.xlsx_content

    def counting(raw: bytes) -> object:
        calls.append(1)
        return parse(raw)

    monkeypatch.setattr(pe, "xlsx_content", counting)
    return calls


def test_an_export_with_one_workbook_parses_it_once(monkeypatch):
    calls = _counted(monkeypatch)
    export = pe.read_export(synth.files(synth.clean()))
    assert len(export.holdings) == 7
    assert len(calls) == 1  # the holdings workbook; the other parts are CSV files
    calls.clear()
    assert validate_export(synth.files(synth.clean()), run_date=RUN_DATE).ok
    assert len(calls) == 1
    calls.clear()
    pe.recognise(synth.files(synth.clean()))
    assert len(calls) == 1


def test_outside_a_reading_each_call_parses_again_and_inside_one_it_does_not(monkeypatch):
    raw = synth.files(synth.clean())[BOOK]
    calls = _counted(monkeypatch)
    pe.workbook_sheets(raw)
    pe.sheet_rows(raw, "Holdings")
    assert len(calls) == 2
    calls.clear()
    with pe.reading():
        pe.workbook_sheets(raw)
        assert pe.sheet_rows(raw, "Holdings") == pe.sheet_rows(raw, "Holdings")
        pe.far_cells(raw, "Holdings")
    assert len(calls) == 1


@pytest.mark.parametrize("exact_first", [False, True])
def test_exact_sheet_reads_keep_distinct_titles_and_share_the_resolved_cache(
    monkeypatch: pytest.MonkeyPatch, *, exact_first: bool
) -> None:
    """Mocked workbook for Northbridge Holdings plc, 2026-03-31, synthetic quotes."""
    first = {(1, 1): Span(locator="sheet:Loan%20quotes!A1", text="97.25")}
    later = {(1, 1): Span(locator="sheet:Loan%20%20quotes!A1", text="98.50")}
    raw = b"synthetic quote workbook"
    parses: list[bytes] = []
    layouts: list[str] = []
    layout = pe._layout

    def parse(raw: bytes) -> pe.Book:
        parses.append(raw)
        return pe.Book({"Loan quotes": first, "Loan  quotes": later, "Empty": {}})

    def layout_counted(
        sheet: Mapping[tuple[int, int], Span], date1904: bool, cached: bool
    ) -> tuple[pe.Rows, int]:
        layouts.append(sheet[1, 1].text if sheet else "empty")
        return layout(sheet, date1904, cached)

    monkeypatch.setattr(pe, "_parse_book", parse)
    monkeypatch.setattr(pe, "_layout", layout_counted)

    with pe.reading():
        assert pe.workbook_sheets(raw) == ("Loan quotes", "Loan  quotes", "Empty")
        if exact_first:
            assert pe.sheet_rows(raw, "Loan  quotes", exact=True) == [(1, [pe.Cell("98.50")])]
        assert pe.sheet_rows(raw, "  LOAN   QUOTES ") == [(1, [pe.Cell("97.25")])]
        assert pe.sheet_rows(raw, "Loan  quotes") == [(1, [pe.Cell("97.25")])]
        assert pe.sheet_rows(raw, "Loan quotes", exact=True) == [(1, [pe.Cell("97.25")])]
        assert pe.sheet_rows(raw, "Loan  quotes", exact=True) == [(1, [pe.Cell("98.50")])]
        assert pe.sheet_rows(raw, "Loan   quotes", exact=True) is None
        assert pe.sheet_rows(raw, "LOAN QUOTES", exact=True) is None
        assert pe.sheet_rows(raw, "Empty", exact=True) == []
        assert pe.far_cells(raw, "loan quotes") == 0

    assert parses == [raw]
    assert sorted(layouts) == ["97.25", "98.50", "empty"]


SHEET = "xl/worksheets/sheet1.xml"


def _text_cell(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def _far(rows: int) -> bytes:
    """A header in A1:C1, one more cell in XFD1 (column 16,384) and `rows` rows under it."""
    lines: list[list[object] | None] = [["Name", "Weight", "Market Value"]]
    lines += [[f"Name {n}", 1, 10] for n in range(rows)]
    raw = pack.book_bytes([("holdings", lines)])
    return pack.edited(
        raw, SHEET, {'</row><row r="2"': _text_cell("XFD1", "x") + '</row><row r="2"'}
    )


def test_a_cell_far_to_the_right_of_its_row_is_left_out_so_rows_stay_narrow():
    raw = _far(80)
    rows = pe.sheet_rows(raw, "holdings")
    assert rows is not None
    assert len(rows) == 81
    # Row 1 is A1:C1; XFD1 is 16,381 empty columns past C1, more than `FAR_COLUMNS` (100).
    assert max(len(cells) for _, cells in rows) == 3
    assert [cell.text for cell in rows[0][1]] == ["Name", "Weight", "Market Value"]
    assert pe.far_cells(raw, "holdings") == 1
    assert pe.FAR_COLUMNS == 100


def test_a_row_is_as_long_as_its_own_last_cell():
    raw = pack.book_bytes([("s", [["a", "b", "c", "d"], ["e"], None, [None, None, "f"]])])
    rows = pe.sheet_rows(raw, "s")
    assert [(number, [cell.text for cell in cells]) for number, cells in rows or []] == [
        (1, ["a", "b", "c", "d"]),
        (2, ["e"]),
        (4, ["", "", "f"]),
    ]
    assert pe.far_cells(raw, "s") == 0


def test_a_cell_100_empty_columns_past_the_one_before_is_kept_and_101_is_not():
    # A1, then a cell with 100 empty columns between (column 102, CX), then one with 101 (CY2).
    raw = pack.book_bytes([("s", [["a"], ["b"]])])
    raw = pack.edited(
        raw,
        SHEET,
        {
            '</row><row r="2"': _text_cell("CX1", "near") + '</row><row r="2"',
            "</row></sheetData>": _text_cell("CY2", "far") + "</row></sheetData>",
        },
    )
    rows = dict(pe.sheet_rows(raw, "s") or [])
    assert (len(rows[1]), rows[1][101].text) == (102, "near")
    assert len(rows[2]) == 1
    assert pe.far_cells(raw, "s") == 1


def test_a_1904_workbooks_date_cells_count_from_1904():
    # openpyxl writes 24 November 2026 as 44,888 days after 1 January 1904 (46,350 after
    # 30 December 1899 in the 1900 system, 1,462 days more).
    lines: list[list[object] | None] = [["As of Date", date(2026, 11, 24)]]
    for date1904, serial in ((True, "44888"), (False, "46350")):
        raw = pack.book_bytes([("s", lines)], date1904=date1904)
        [(_, [_, cell])] = pe.sheet_rows(raw, "s") or []
        assert (cell.text, cell.date_format, cell.date1904) == (serial, True, date1904)
        assert pe.read_date(cell) == date(2026, 11, 24)


# A2 holds `=B2*2` with the stored value 400, A3 `=B3*2` with none, A4 a text formula.
FORMULAS = {
    '<c r="A2" t="n"><v>1</v></c>': '<c r="A2"><f>B2*2</f><v>400</v></c>',
    '<c r="A3" t="n"><v>1</v></c>': '<c r="A3"><f>B3*2</f></c>',
    '<c r="A4" t="n"><v>1</v></c>': '<c r="A4" t="str"><f>B4&amp;""</f><v>Aster Co</v></c>',
}


def test_a_formula_cell_is_its_stored_value_in_a_reading_that_asks_for_it():
    lines: list[list[object] | None] = [["Head"], [1, 200], [1, 300], [1, "Aster"]]
    raw = pack.edited(pack.book_bytes([("s", lines)]), SHEET, FORMULAS)
    with pe.reading(cached_formulas=True):
        rows = dict(pe.sheet_rows(raw, "s") or [])
    assert rows[2][0] == pe.Cell("400", numeric=True, formula=True)
    assert rows[3][0] == pe.Cell("", formula=True)  # no stored value: blank
    assert rows[4][0] == pe.Cell("Aster Co", formula=True)
    # The export's own check reads a formula cell as before: its formula and stored value, which
    # no figure reads.
    plain = dict(pe.sheet_rows(raw, "s") or [])
    assert plain[2][0].text == "Formula: B2*2\nStored cache: 400"
    assert plain[3][0].text == "Formula: B3*2\nStored cache: [absent]"


# --- Holdings columns: the whole header first, then whole words ----------------------------------


def _columns(header: list[str]) -> dict[str, int] | None:
    found = pe.holdings_header([(1, [pe.Cell(text) for text in header])])
    return None if found is None else found[1]


def test_a_rating_bucket_column_before_the_ratings_does_not_take_the_ratings():
    header = [h for h in pack.PACK_HEADER if h != "Rating Bucket"]
    header.insert(header.index("Ratings"), "Rating Bucket")
    columns = _columns(header)
    assert columns is not None
    assert (header[columns["ratings"]], columns["ratings"]) == ("Ratings", 8)


def test_a_price_per_100_par_or_a_position_id_is_never_the_par():
    header = ["Ticker", "Borrower Name", "Index Sector", "Mid Price (per 100 par)", "Par", "Bid"]
    assert _columns(header) == {"ticker": 0, "borrower": 1, "sector": 2, "par": 4, "bid": 5}
    # With no par column but the price and a position id: no par, so not a holdings table.
    header = ["Ticker", "Borrower Name", "Index Sector", "Mid Price (per 100 par)", "Position ID"]
    assert "par" not in (_columns(header) or {})
    assert not pe.is_holdings([header, ["A", "B", "C", "100", "P-1"]])


def test_words_are_matched_whole_so_an_admin_agent_is_not_a_discount_margin():
    header = ["Borrower Name", "Admin Agent", "Index Sector", "Holdings", "Mid 3Y DM", "Margin"]
    assert _columns(header) == {"borrower": 0, "sector": 2, "par": 3, "dm": 4, "margin": 5}
    # Nor is a `Midyield` a yield, a `Bidder` a bid or a `Tasker` an ask.
    header = ["Borrower Name", "Midyield", "Bidder", "Tasker", "Holdings"]
    assert _columns(header) == {"borrower": 0, "par": 4}


# --- A holdings CSV is part of an export only beside a mandate or constraints file ---------------


def test_a_lone_holdings_csv_is_not_a_portfolio_export():
    files = pack.pack_files()
    lone = {pack.PACK_HOLDINGS: files[pack.PACK_HOLDINGS]}
    assert pe.parts(lone) == []
    assert pe.recognise(lone) == {}
    report = validate_export(lone, run_date=RUN_DATE)
    assert (report.files, report.rows) == ((), 0)
    # Beside the constraints alone, or the mandate alone, it is the export's holdings.
    for other in (pack.PACK_CONSTRAINTS, pack.PACK_MANDATE):
        pair = {**lone, other: files[other]}
        assert pe.recognise(pair)[pack.PACK_HOLDINGS] == "holdings"


def test_a_holdings_csv_beside_only_an_exposure_report_is_not_the_holdings():
    files = synth.csv_files(synth.clean())
    pair = {name: files[name] for name in (synth.EXPOSURE, synth.HOLDINGS_CSV)}
    assert pe.recognise(pair) == {synth.EXPOSURE: "exposure"}


# --- Percent cells, unnamed sectors, strict limits (S10-1-1, S10-1-5, S10-1-4) -------------------


@pytest.mark.parametrize("sector", ["", "#N/A N/A"])
def test_a_holding_without_a_sector_is_no_sector_and_keeps_its_value(sector):
    def recomputed(spec):
        export = pe.read_export(synth.files(spec))
        pe.type_rows(export.holdings)
        return pe.recompute(export.holdings)

    base = recomputed(synth.clean())
    spec = synth.clean()
    for holding in spec.holdings:
        if holding[0] == "FERN":
            holding[2] = sector
    found = recomputed(spec)
    assert len(found.sectors) == len(base.sectors) == 3
    assert found.value == base.value
    report = validate_export(synth.files(spec), run_date=date(2025, 3, 31))
    assert not [i for i in report.issues if "number of sectors" in i.problem]
    named = [i.problem for i in report.issues if "no sector or borrower name" in i.problem]
    assert len(named) == 1 and "Index Sector on row" in named[0]


# --- A cell keeps its percent format, unit and operator -------------------------------------------

YIELD_LINE = "par-weighted yield to maturity, values outside -10% to 100% left out: 8.61%"


def _percent_yields(files: dict[str, bytes], code: str) -> dict[str, bytes]:
    book = load_workbook(io.BytesIO(files[synth.HOLDINGS]))
    column = synth.HOLDING_HEADER.index("Mid YTM") + 1
    for (cell,) in book["Holdings"].iter_rows(min_row=2, min_col=column, max_col=column):
        cell.value = cell.value / 100
        cell.number_format = code
    out = io.BytesIO()
    book.save(out)
    return {**files, synth.HOLDINGS: out.getvalue()}


@pytest.mark.parametrize("code", ["0.00%", "#,##0.00%;[Red]-#,##0.00%"])
def test_a_percent_formatted_yield_is_read_as_percent(code):
    files = _percent_yields(synth.files(synth.clean()), code)
    report = validate_export(files, run_date=RUN_DATE)
    assert YIELD_LINE in report.recomputed
    assert report.ok


def test_percent_formatted_sector_shares_and_limits_reconcile():
    files = synth.workbook_files(synth.clean())
    book = load_workbook(io.BytesIO(files[synth.BOOK]))
    changed = 0
    for row in book["Exposure Report"].iter_rows():
        if row[0].value in ("Software", "Healthcare") and str(row[1].value).endswith("%"):
            row[1].value = float(str(row[1].value).rstrip("%")) / 100
            row[1].number_format = "0.00%"
            row[3].value = 0.40
            row[3].number_format = "0.0%"
            changed += 1
    assert changed == 2
    out = io.BytesIO()
    book.save(out)
    report = validate_export({synth.BOOK: out.getvalue()}, run_date=synth.AS_OF)
    assert not any("a breach" in issue.problem for issue in report.issues)
    assert [pe.render(issue) for issue in report.issues] == []
    assert report.ok


def test_margins_written_with_a_percent_sign_are_converted_to_bps():
    spec = synth.clean()
    at = synth.HOLDING_HEADER.index("Margin")
    for row in spec.holdings:
        row[at] = f"{row[at] / 100:.2f}%"
    report = validate_export(synth.csv_files(spec), run_date=RUN_DATE)
    assert "par-weighted margin: 361.25 bps" in report.recomputed
    assert report.ok


def test_a_bid_written_as_a_bound_is_unreadable_and_not_used():
    spec = synth.clean()
    bid = synth.HOLDING_HEADER.index("Bid")
    spec.holdings[0][bid] = "<99.5"
    report = validate_export(synth.csv_files(spec), run_date=RUN_DATE)
    assert not report.ok
    assert any(
        "Bid cannot be read as a number or date with its unit on row 2" in issue.problem
        for issue in report.issues
    )
    assert "positions with no price: 1, par 20,000,000" in report.recomputed
    export = pe.read_export(synth.csv_files(spec))
    pe.type_rows(export.holdings)
    assert "bid" not in export.holdings[0].numbers


@pytest.mark.parametrize(("column", "text"), [("Mid YTM", "8 x"), ("Bid", "99.5%")])
def test_a_cell_in_a_unit_the_column_does_not_take_is_unreadable(column, text):
    spec = synth.clean()
    spec.holdings[0][synth.HOLDING_HEADER.index(column)] = text
    export = pe.read_export(synth.csv_files(spec))
    tallies = pe.type_rows(export.holdings)
    key = {"Mid YTM": "ytm", "Bid": "bid"}[column]
    assert tallies["Holdings"].unreadable[key] == [2]
    assert key not in export.holdings[0].numbers


def test_a_yield_in_bps_is_converted_to_percent():
    spec = synth.clean()
    spec.holdings[0][synth.HOLDING_HEADER.index("Mid YTM")] = "800 bps"
    export = pe.read_export(synth.csv_files(spec))
    pe.type_rows(export.holdings)
    assert export.holdings[0].numbers["ytm"] == Decimal(8)


@pytest.mark.parametrize(
    ("stored", "code", "shown"),
    [
        ("0.397", "0.00%", "39.70%"),
        ("0.4", "0.0%", "40.0%"),
        ("0.08615", "0.00%", "8.615%"),
        ("0.35100000000000003", "0.00%", "35.10%"),
        ("1", "0%", "100%"),
        ("0.0861", "builtin:10", "8.61%"),
        ("0.5", "builtin:9", "50%"),
        ("Formula: =A1\nStored cache: x", "0.00%", "Formula: =A1\nStored cache: x"),
        ("NaN", "0.00%", "NaN"),
        ("0", "0.00%", "0.00%"),
        ("8.61E-2", "0.00%", "8.61%"),
        ("1E+2000", "0.00%", "1E+2000"),
        ("1E+9998", "0.00%", "1E+9998"),
        ("1E-20000", "0.00%", "1E-20000"),
        ("1_000", "0.00%", "1_000"),
        (" 0.5", "0.00%", " 0.5"),
    ],
)
def test_percent_text_scales_exactly_and_shows_the_formats_places(stored, code, shown):
    assert pe.percent_text(stored, code) == shown


def test_a_strict_limit_is_breached_at_its_own_value():
    strict = quantity("< 35.1% NAV")
    assert strict is not None and strict.strict and strict.operator == "<="
    assert pe._breached(strict, Decimal("35.1"))
    assert not pe._breached(strict, Decimal("35.0"))
    loose = quantity("≤ 35.1% NAV")
    assert loose is not None and not pe._breached(loose, Decimal("35.1"))
    floor = quantity("> 5%")
    assert floor is not None and pe._breached(floor, Decimal(5))


# --- Third round: percent holdings cells, vendor-token tickers, unspaced ratings (S10-2-*) -------


def _percent_holdings_report():
    import io

    from openpyxl import load_workbook

    ((name, raw),) = synth.workbook_files(synth.clean()).items()
    book = load_workbook(io.BytesIO(raw))
    sheet = book["Holdings"]
    column = [cell.value for cell in sheet[1]].index("Mid YTM") + 1
    for row in range(2, sheet.max_row + 1):
        cell = sheet.cell(row, column)
        if isinstance(cell.value, int | float):
            cell.value, cell.number_format = cell.value / 100, "0.00%"
    out = io.BytesIO()
    book.save(out)
    return validate_export({name: out.getvalue()}, run_date=date(2025, 3, 31))


def test_a_percent_cell_on_the_holdings_sheet_is_read_as_the_percentage_it_shows():
    report = _percent_holdings_report()
    assert report.ok, [i.problem for i in report.issues]
    ((name, raw),) = synth.workbook_files(synth.clean()).items()
    control = validate_export({name: raw}, run_date=date(2025, 3, 31))
    yields = [line for line in report.recomputed if "yield" in line.lower()]
    assert yields and yields == [line for line in control.recomputed if "yield" in line.lower()]
    assert "8.61%" in yields[0]


def test_a_holdings_percent_cell_keeps_its_stored_fraction_in_cells():
    ytm = pe.Cell("0.08612", numeric=True, percent_format=True)
    when = pe.Cell("45747", numeric=True, date_format=True)
    holding = pe._holding("Holdings", 2, [ytm, when], {"ytm": 0, "maturity": 1})
    assert holding.text["ytm"] == "8.612%"
    assert holding.cells["ytm"].text == "0.08612"
    assert holding.text["maturity"] == "45747"


def test_a_vendor_token_borrower_names_no_borrower_under_a_ticker():
    def found(borrower):
        spec = synth.clean()
        spec.holdings[0][1] = borrower
        report = validate_export(synth.files(spec), run_date=date(2025, 3, 31))
        return [i.problem for i in report.issues if "ticker ASTR names" in i.problem]

    assert found("#N/A N/A") == found("") == []
    rows = [
        pe.Holding(2, "Holdings", {"ticker": "T", "borrower": "#N/A N/A"}, {}),
        pe.Holding(3, "Holdings", {"ticker": "U", "borrower": "#N/A N/A"}, {}),
        pe.Holding(4, "Holdings", {"ticker": "U", "borrower": "Real Co"}, {}),
    ]
    findings = pe.Findings()
    pe.borrower_ticker_findings("f.xlsx", rows, findings)
    assert not findings.issues


@pytest.mark.parametrize(
    ("unspaced", "spaced"),
    [("B2/B", "B2 / B"), ("Caa1/CCC+", "Caa1 / CCC+"), ("Ba3 /BB-", "Ba3 / BB-")],
)
def test_an_unspaced_agency_slash_buckets_like_the_spaced_rating(unspaced, spaced):
    def holding(text):
        return pe.Holding(2, "Holdings", {"ratings": text}, {})

    assert pe.rating_number(holding(unspaced)) == pe.rating_number(holding(spaced)) is not None
    assert pe.rating_bucket(holding(unspaced)) == pe.rating_bucket(holding(spaced)) != "Unrated"


def test_a_vendor_token_rating_is_not_split_at_its_slash():
    holding = pe.Holding(2, "Holdings", {"ratings": "#N/A N/A"}, {})
    assert pe.rating_number(holding) is None


def test_a_rating_cell_that_names_no_rating_is_a_finding_not_silently_unrated():
    def issues(ratings):
        spec = synth.clean()
        spec.holdings[0][7] = ratings
        report = validate_export(synth.files(spec), run_date=date(2025, 3, 31))
        return [
            i.problem for i in report.issues if "Ratings" in i.problem and "rating" in i.problem
        ]

    bad = issues("XYZ")
    assert len(bad) == 1 and "XYZ" in bad[0]
    assert not [p for p in issues("NR") if "XYZ" in p]
    assert not [p for p in issues("B2/B") if "names no rating" in p]


# --- Fourth round: tokens beside an unspaced slash, one S&P rating, 17-digit doubles (S10-3-*) ---


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        ("B1/#N/A N/A", ["B1", "#N/A N/A"]),
        ("#N/A N/A/B+", ["#N/A N/A", "B+"]),
        ("B1 /#N/A N/A", ["B1", "#N/A N/A"]),
        ("B1 / #N/A N/A", ["B1", "#N/A N/A"]),
        ("#N/A Field Not Applicable/B", ["#N/A Field Not Applicable", "B"]),
        ("#N/A", ["#N/A"]),
        ("#N/A N/A", ["#N/A N/A"]),
        ("#DIV/0!", ["#DIV/0!"]),
        ("#DIV/0!/B", ["#DIV/0!", "B"]),
        ("B2/B", ["B2", "B"]),
        ("Ba3 /BB-", ["Ba3", "BB-"]),
    ],
)
def test_a_vendor_token_is_one_agency_part_beside_any_slash(text, parts):
    assert [part.strip() for part in pe.agency_parts(text)] == parts


@pytest.mark.parametrize("dune", ["B1/#N/A N/A", "#N/A N/A/B+", "B1 /#N/A N/A"])
def test_an_unspaced_rating_beside_a_vendor_token_keeps_the_other_agency(dune):
    # Dune Sample Corp (25.00 %) is B1 / B+: Moody's B1 (index 14) or S&P B+ (index 14), bucket B,
    # so the only finding is the token one the spaced spelling `B1 / #N/A N/A` gives (row 6).
    spec = synth.clean()
    for holding in spec.holdings:
        holding[7] = holding[7].replace(" / ", "/")
        if holding[0] == "DUNE":
            holding[7] = dune
    report = validate_export(synth.files(spec), run_date=date(2025, 3, 31))
    assert [i.problem for i in report.issues] == [
        "Ratings holds a vendor error token for an agency on row 6"
    ]
    assert pe.rating_bucket(pe.Holding(6, "Holdings", {"ratings": dune}, {})) == "B"


def test_a_rating_cell_of_one_sp_rating_is_read_on_sps_scale():
    # Birch Imaginary Inc's Ba3 / BB- written BB- alone: S&P index 13, bucket BB; the buckets stay
    # the clean export's, so the export passes.
    def holding(text):
        return pe.Holding(2, "Holdings", {"ratings": text}, {})

    assert pe.rating_number(holding("BB-")) == 13
    assert pe.rating_number(holding("Ba3")) == 13
    assert pe.rating_number(holding("C")) == 21  # on both scales: Moody's first
    spec = synth.clean()
    for row in spec.holdings:
        if row[0] == "BRCH":
            row[7] = "BB-"
    report = validate_export(synth.files(spec), run_date=date(2025, 3, 31))
    assert report.ok, [i.problem for i in report.issues]


# --- Fifth round: plain not-available markers in Ratings, Sector and Borrower (S10-4-*) --------


@pytest.mark.parametrize(
    ("text", "bucket"),
    [
        ("N/A", "Unrated"),
        ("N/A / N/A", "Unrated"),
        ("N/A/N/A", "Unrated"),
        ("N/A / B+", "B"),  # no Moody's rating; S&P B+ is index 14, bucket B (14-16)
        ("n/a / B+", "B"),
        ("N/R / B+", "B"),
    ],
)
def test_a_plain_not_available_marker_is_one_agency_part_that_gives_no_rating(text, bucket):
    assert pe.rating_bucket(pe.Holding(6, "Holdings", {"ratings": text}, {})) == bucket


@pytest.mark.parametrize("dune", ["N/A / N/A", "N/A", "N/A/N/A"])
def test_an_unrated_loan_written_n_a_gives_what_nr_nr_gives(dune):
    # Dune Sample Corp (25.00 % of the 100.0m) unrated breaches C-09 (unrated <= 5.0 % NAV), as
    # the control spelling NR / NR does; no line may put it in IG.
    def problems(ratings):
        spec = synth.clean()
        for holding in spec.holdings:
            if holding[0] == "DUNE":
                holding[7] = ratings
        return [i.problem for i in validate_export(synth.files(spec), run_date=RUN_DATE).issues]

    control = problems("NR / NR")
    assert any(p.startswith("C-09: on the holdings' 25.00% (unrated)") for p in control)
    assert problems(dune) == control


@pytest.mark.parametrize("dune", ["N/A / B+", "n/a / B+", "N/R / B+"])
def test_an_sp_only_rating_beside_a_not_available_marker_names_a_rating(dune):
    # Dune's B1 / B+ written with no Moody's: S&P B+ keeps bucket B, so the export passes.
    spec = synth.clean()
    for holding in spec.holdings:
        if holding[0] == "DUNE":
            holding[7] = dune
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    assert not [i.problem for i in report.issues if "names no rating" in i.problem]
    assert report.ok, [i.problem for i in report.issues]


@pytest.mark.parametrize(
    ("column", "tickers", "marker"),
    [
        (2, ("FERN",), "N/A"),
        (2, ("FERN",), "n/a"),
        (2, ("FERN",), "-"),
        (2, ("FERN",), "—"),
        (1, ("BRCH", "FERN"), "N/A"),
        (1, ("BRCH", "FERN"), "-"),
    ],
)
def test_a_not_applicable_sector_or_borrower_names_nothing_as_an_empty_cell_does(
    column, tickers, marker
):
    def problems(text):
        spec = synth.clean()
        for holding in spec.holdings:
            if holding[0] in tickers:
                holding[column] = text
        return [i.problem for i in validate_export(synth.files(spec), run_date=RUN_DATE).issues]

    control = problems("")
    assert any(p.startswith("no sector or borrower name") for p in control)
    assert problems(marker) == control


# The seven positions' figures, worked by hand from `POSITIONS`: par 20.0m + 10.0m + 15.0m +
# 10.0m + 25.0m + 10.0m + 10.0m = 100,000,000; market value at mid 100,000,000; six borrowers.
SEVEN = (
    "positions with a par: 7; par 100,000,000",
    "market value at mid of the 7 priced positions: 100,000,000",
    "borrowers: 6; tickers: 6; sectors: 3",
    "largest borrower: Aster Fictional Co, 29.80% of market value",
)


@pytest.mark.parametrize(
    ("column", "label", "priced"), [(1, "Total", False), (0, "Grand Total", True)]
)
def test_a_totals_row_at_the_foot_of_the_holdings_is_not_a_position(column, label, priced):
    spec = synth.clean()
    total: list[object] = [""] * len(spec.holdings[0])
    total[column] = label
    total[-1] = 100_000_000  # the sum of the seven pars
    if priced:
        total[11], total[12] = 99.75, 100.25
    spec.holdings.append(total)
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    assert report.rows == 7
    assert all(line in report.recomputed for line in SEVEN)
    assert report.ok, [i.problem for i in report.issues]  # a left-out total is no defect
    rows = len(synth.clean().holdings) + 2  # the header on row 1, then the seven positions
    assert f"Holdings: total, subtotal and note rows on row {rows}; not read as positions" in (
        report.notes
    )


def test_the_note_row_rule_is_one_shared_by_both_holdings_readers():
    import deploy_workflow.reference_portfolios as rp

    assert not hasattr(rp, "_is_note")
    assert pe.row_kind({"borrower": "Grand Total"}, "Grand Total") == "total"
    assert pe.row_kind({"borrower": "Source: Bloomberg L.P."}, "Source: Bloomberg L.P.") == "note"
    assert pe.row_kind({"borrower": "Aster Fictional Co"}, "ASTR") == "position"


OTHER_REPORT = "SYNTHETIC CP-6A Exposure Report 2025-02.csv"


def _concentration() -> dict[str, bytes]:
    spec = synth.clean()
    synth.BROKEN["concentration"](spec)  # Aster stated 35.00 %; the holdings give 29.80 %
    return synth.files(spec)


def test_two_exposure_reports_are_one_layout_finding_naming_both():
    clean, broken = synth.files(synth.clean()), _concentration()
    report = validate_export({**clean, OTHER_REPORT: broken[REPORT]}, run_date=RUN_DATE)
    assert not report.ok
    problem = (
        f"2 files hold the exposure report: {OTHER_REPORT}, {REPORT}; check one export at a time"
    )
    assert [(i.sheet, i.problem) for i in report.issues if "hold the" in i.problem] == [
        ("layout", problem)
    ]


def test_a_finding_names_the_file_whose_rows_were_read():
    clean, broken = synth.files(synth.clean()), _concentration()
    report = validate_export({**broken, OTHER_REPORT: clean[REPORT]}, run_date=RUN_DATE)
    assert {i.file for i in report.issues if "35.00%" in i.problem} == {REPORT}


def test_an_archive_copy_beside_the_current_export_fails_the_check():
    clean = synth.files(synth.clean())
    files = {**_concentration(), **{f"archive/{name}": raw for name, raw in clean.items()}}
    report = validate_export(files, run_date=RUN_DATE)
    assert not report.ok
    assert sorted(i.problem.split(":")[0] for i in report.issues if "hold the" in i.problem) == [
        "2 files hold the exposure report",
        "2 files hold the holdings",
        "2 files hold the mandate",
    ]


LONG_FIELD = ("id,note\n1," + "word " * 30_000 + "\n").encode()  # one 150,000-character field


def test_a_csv_the_reader_refuses_that_is_no_export_file_is_skipped():
    assert pe.recognise({"lender notes.csv": LONG_FIELD}) == {}
    files = {**synth.files(synth.clean()), "lender notes.csv": LONG_FIELD}
    assert validate_export(files, run_date=RUN_DATE).ok


def test_a_refused_csv_named_as_an_export_file_is_one_layout_finding():
    name = "SYNTHETIC CP-6A Exposure Report.csv"
    assert pe.recognise({name: LONG_FIELD}) == {}
    report = validate_export({**synth.files(synth.clean()), name: LONG_FIELD}, run_date=RUN_DATE)
    assert not report.ok
    refused = [i for i in report.issues if i.file == name and i.sheet == "layout"]
    assert len(refused) == 1
    assert "field larger than field limit (131072)" in refused[0].problem


def test_a_refused_csv_whose_first_row_is_an_export_header_is_one_layout_finding():
    raw = b"Section,Field,Value\n" + LONG_FIELD
    report = validate_export({"notes.csv": raw}, run_date=RUN_DATE)
    assert [(i.file, i.sheet) for i in report.issues] == [("notes.csv", "layout")]


@pytest.mark.parametrize("dune", ["Not Rated", "Unrated", "NR", "not rated", "-", "—", "NA"])
def test_a_not_rated_word_or_mark_reads_as_no_rating_as_nr_does(dune):
    def problems(ratings):
        spec = synth.clean()
        for holding in spec.holdings:
            if holding[0] == "DUNE":
                holding[7] = ratings
        return [i.problem for i in validate_export(synth.files(spec), run_date=RUN_DATE).issues]

    control = problems("NR")
    assert any(p.startswith("C-09: on the holdings' 25.00% (unrated)") for p in control)
    assert sorted(problems(dune)) == sorted(control)
    assert any("names no rating" in p for p in problems("XYZ"))


# --- One cell and one row classifier for both holdings readers (S10 round 7) ----------------------

_SPARSE = ("Rossini S.à r.l.", "Lottomatica s.p.a.", "Total Produce plc", "Total S.A.")
_NAMES = (*_SPARSE, "TotalEnergies SE", "Notes Co", "Sum Holdings", "Totals Ltd")
_PRICES = "Prices are indicative and subject to change."


@pytest.mark.parametrize(
    ("texts", "first", "expected"),
    [
        *(({"borrower": name}, name, "position") for name in _NAMES),
        ({"borrower": "Bank of America Corp."}, "Bank of America Corp.", "position"),
        ({"ticker": "SUM", "loan": "FERN TL"}, "SUM", "position"),  # a loan name: a position
        ({"borrower": "Total"}, "Total", "total"),
        ({"borrower": "Total:"}, "Total:", "total"),
        ({"ticker": "Grand Total"}, "Grand Total", "total"),
        ({"sector": "Software Total"}, "Software Total", "total"),
        ({"borrower": "Total Portfolio"}, "Total Portfolio", "total"),
        ({"borrower": "Total (USD)"}, "Total (USD)", "total"),
        ({"borrower": "Sub-total"}, "Sub-total", "total"),
        ({"borrower": "Sum"}, "Sum", "total"),
        ({"borrower": "Source: Bloomberg L.P."}, "Source: Bloomberg L.P.", "note"),
        ({"borrower": _PRICES}, _PRICES, "note"),
    ],
)
def test_a_holdings_row_is_a_position_a_total_or_a_note_by_one_rule(texts, first, expected):
    assert pe.row_kind(texts, first) == expected


@pytest.mark.parametrize(
    ("label", "rank", "expected"),
    [
        ("Top 10 Total", "", "total"),
        ("Top 20 Subtotal", "", "subtotal"),
        ("TotalEnergies", "", "row"),
        ("Total Produce", "4", "row"),  # a ranked row is an issuer, whatever its name
    ],
)
def test_an_exposure_label_is_a_total_only_as_a_whole_word_on_an_unranked_row(
    label, rank, expected
):
    assert pe._label_kind(label, rank) == expected


_KEYED = ("positions with a par: 7; par 100,000,000", "borrowers: 6; tickers: 6; sectors: 3")


def _fern_renamed(name: str, short: str | None = None) -> synth.Spec:
    """The clean export with Fern Placeholder SA renamed everywhere (and its short name, `Fern`, in
    the exposure report when `short` is given)."""
    spec = synth.clean()
    for rows in (spec.mandate, spec.constraints, spec.fit_constraints, spec.exposure):
        for row in rows:
            for i, value in enumerate(row):
                if isinstance(value, str) and "Fern Placeholder SA" in value:
                    row[i] = value.replace("Fern Placeholder SA", name)
                elif short is not None and value == "Fern":
                    row[i] = short
    for row in spec.holdings:
        if row[1] == "Fern Placeholder SA":
            row[1] = name
    return spec


@pytest.mark.parametrize("name", ["Rossini S.à r.l.", "Lottomatica s.p.a."])
def test_a_borrower_with_a_lower_case_legal_form_is_a_position(name):
    report = validate_export(synth.files(_fern_renamed(name)), run_date=RUN_DATE)
    assert (report.ok, report.rows) == (True, 7)  # 20 + 10 + 15 + 10 + 25 + 10 + 10 = 100.0m
    assert all(line in report.recomputed for line in _KEYED)


_TOTAL_NAMED = [("Total Produce", "Total Produce plc"), ("TotalEnergies", "TotalEnergies SE")]


@pytest.mark.parametrize(("short", "name"), _TOTAL_NAMED)
def test_an_issuer_named_total_in_the_top_10_is_no_total_row(short, name):
    report = validate_export(synth.files(_fern_renamed(name, short)), run_date=RUN_DATE)
    assert report.ok, [i.problem for i in report.issues]


@pytest.mark.parametrize(
    "rows",
    [
        # Excel's Data > Subtotal: Software 20 + 10 + 10 = 40m, Chemicals 15 + 10 = 25m,
        # Healthcare 25 + 10 = 35m, Grand Total 100m, each in the sector column with its par.
        ((2, "Software Total", 40_000_000), (2, "Chemicals Total", 25_000_000),
         (2, "Healthcare Total", 35_000_000), (2, "Grand Total", 100_000_000)),
        ((1, "Total Portfolio", 100_000_000),),
        ((1, "Total (USD)", 100_000_000),),
    ],
)  # fmt: skip
def test_a_labelled_totals_row_is_left_out_of_the_holdings(rows):
    spec = synth.clean()
    for column, label, par in rows:
        row: list[object] = [""] * len(spec.holdings[0])
        row[column], row[-1] = label, par
        spec.holdings.append(row)
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    assert report.rows == 7
    assert all(line in report.recomputed for line in _KEYED)


def test_an_unnamed_position_whose_ticker_is_sum_is_kept_with_one_finding():
    spec = synth.clean()
    for row in spec.holdings:
        if row[1] == "Fern Placeholder SA":
            row[0], row[1] = "SUM", ""
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    assert report.rows == 7  # row 8 keeps FERN TL, its FIGI and its 10.0m par
    assert "positions with a par: 7; par 100,000,000" in report.recomputed
    assert len([i for i in report.issues if "Borrower on row 8" in i.problem]) == 1


def _cr(raw: bytes) -> bytes:
    return raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r")


@pytest.mark.parametrize("name", ["CP-6A Monthly Report 2025-03.csv", REPORT])
def test_a_csv_with_carriage_return_line_endings_reads_as_with_line_feeds(name):
    files = synth.files(synth.broken("concentration"))
    files[name] = _cr(files.pop(REPORT))
    report = validate_export(files, run_date=RUN_DATE)
    largest = [i.problem for i in report.issues if "largest issuer's share" in i.problem]
    assert not report.ok
    assert largest and "35.00%" in largest[0]  # stated 35.00 %; the holdings give 29.8 / 100
    assert not [i for i in report.issues if "refuses the file" in i.problem]


def test_a_carriage_return_issuer_csv_named_exposure_is_no_export():
    raw = _cr(b"Currency,Exposure (USD m),Hedged\nEUR,120,Yes\nGBP,45,No\n")
    assert pe.recognise({"Interest rate exposure.csv": raw}) == {}


def test_two_holdings_files_send_no_figures_of_what_the_holdings_give():
    current = synth.clean()
    current.holdings[4][-1] = 35_000_000  # Dune 25.0m -> 35.0m: this month's par 110.0m
    archived = {f"archive/{name}": raw for name, raw in synth.files(synth.clean()).items()}
    report = validate_export({**synth.files(current), **archived}, run_date=RUN_DATE)
    assert any("hold the holdings" in i.problem for i in report.issues)
    assert (report.ok, report.recomputed, report.table) == (False, (), ())


def test_a_refused_issuer_csv_whose_name_holds_holdings_is_no_export():
    raw = 'Line item,FY2023,FY2024,Note\nRevenue,100,110,\nEBITDA,20,22,"' + "x" * 150_000 + '"\n'
    assert pe.recognise({"Ardagh Holdings FY2024 financials.csv": raw.encode()}) == {}


def test_a_windows_1252_export_reads_as_its_utf_8_copy():
    def saved(encoding: str) -> dict[str, bytes]:
        return {
            name: raw.decode("utf-8")
            .replace("≤", "<=")
            .replace("≥", ">=")
            .replace("Δ", "Chg")
            .encode(encoding)
            if name.endswith(".csv")
            else raw
            for name, raw in synth.files(synth.clean()).items()
        }

    utf8, ansi = (validate_export(saved(e), run_date=RUN_DATE) for e in ("utf-8", "cp1252"))
    assert (utf8.ok, [i.problem for i in utf8.issues]) == (True, [])
    assert (ansi.ok, [i.problem for i in ansi.issues]) == (True, [])  # 0x97 is the em dash


def test_the_csv_decoder_reads_utf_8_then_windows_1252_and_refuses_the_rest():
    assert decode_csv_text("\ufeffa,é".encode()) == "\ufeffa,é"  # a BOM is the caller's to strip
    assert decode_csv_text("caf\u00e9 \u2014".encode("cp1252")) == "café —"
    for raw in (b"caf\x81", b"a\x8d\x8f\x90\x9d"):  # the five bytes cp1252 leaves undefined
        with pytest.raises(CsvDecodeError):
            decode_csv_text(raw)
    assert issubclass(CsvDecodeError, ValueError)


def test_csv_rows_read_a_bom_and_refuse_a_file_that_is_neither_utf_8_nor_windows_1252():
    assert pe.csv_rows("\ufeffa,b\n".encode()) == [["a", "b"]]
    assert pe.csv_rows(b"a,caf\xe9\n") == [["a", "café"]]
    with pytest.raises(CsvDecodeError):
        pe.csv_rows(b"a,b\x81\n")


def test_an_export_csv_with_undecodable_bytes_is_refused_and_any_other_csv_is_skipped():
    files = synth.files(synth.clean())
    mandate = "SYNTHETIC CP-6A Mandate File.csv"
    files[mandate] += b"\nBad,\x81\n"  # 0x81 is undefined in Windows-1252
    report = validate_export(files, run_date=RUN_DATE)
    assert any(i.file == mandate and "refuses the file" in i.problem for i in report.issues)
    assert pe.recognise(files)[mandate] == pe.UNREADABLE
    other = {"Interest rate notes.csv": b"Line item,FY2024\nRevenue,\x81\n"}
    assert pe.recognise(other) == {}


def test_a_ranking_written_n_a_holds_no_rating():
    def problems(ranking: str) -> list[str]:
        spec = synth.clean()
        for holding in spec.holdings:
            if holding[0] == "DUNE":
                holding[6] = ranking
        return [i.problem for i in validate_export(synth.files(spec), run_date=RUN_DATE).issues]

    assert "Ranking on row 6 holds a rating, 'B2 / B'" in problems("B2 / B")
    found = problems("N/A")
    assert any(p.startswith("Ranking states no lien") and "row 6" in p for p in found)
    assert not [p for p in found if "holds a rating" in p]


def test_the_self_check_refuses_no_files_and_a_repeated_file_name(tmp_path):
    none = pe.validate_export_paths([], run_date=RUN_DATE)
    assert not none.ok
    assert "nothing was checked" in none.issues[0].problem
    for folder in ("current", "archive"):
        (tmp_path / folder).mkdir()
        for name, raw in synth.files(synth.clean()).items():
            (tmp_path / folder / name).write_bytes(raw)
    paths = sorted(tmp_path.rglob("*.*"))
    report = pe.validate_export_paths(paths, run_date=RUN_DATE)
    assert not report.ok
    assert "two files have this name" in report.issues[0].problem


def test_a_numeric_date_that_reads_two_ways_is_unread():
    assert pe.text_date("05/03/2025") is None
    assert pe.text_date("03/31/2025") == date(2025, 3, 31)  # only month first
    assert pe.text_date("31/03/2025") == date(2025, 3, 31)  # only day first
    assert pe.text_date("12/12/2025") == date(2025, 12, 12)  # the same either way


@pytest.mark.parametrize(
    ("code", "places"),
    [
        ("0.00%", 2),
        ("0.0%", 1),
        ("0%", 0),
        ("#,##0.00%", 2),
        ("0.00%;[Red]-0.00%", 2),
        ('"x"0.00%', 2),
        ("[Red]0.0%", 1),
        ("0.0_)%", 1),
        ("0.0_0%", 1),
        ("0.00E+00%", 2),
        ("0.0 0%", 2),
        ("builtin:9", 0),
        ("builtin:10", 2),
    ],
)
def test_format_places_counts_every_digit_placeholder_after_the_point(code, places):
    assert pe._format_places(code) == places


def test_a_percent_cell_stored_beyond_a_double_does_not_break_the_check():
    files = synth.workbook_files(synth.clean())
    book = load_workbook(io.BytesIO(files[synth.BOOK]))
    done = 0
    for row in book["Exposure Report"].iter_rows():
        if row[0].value == "Software" and str(row[1].value).endswith("%"):
            row[1].value = 0.123456
            row[1].number_format = "0.00%"
            done += 1
    assert done == 1
    raw = io.BytesIO()
    book.save(raw)
    out = io.BytesIO()
    with zipfile.ZipFile(raw) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename.startswith("xl/worksheets/") and b"<v>0.123456</v>" in data:
                data = data.replace(b"<v>0.123456</v>", b"<v>1E+2000</v>", 1)
                done += 1
            dst.writestr(item, data)
    assert done == 2
    report = validate_export({synth.BOOK: out.getvalue()}, run_date=synth.AS_OF)
    assert report.files


def test_an_unread_tranche_is_reported_and_the_total_is_not_compared_with_a_partial_sum():
    spec = synth.clean()
    place = next(i for i, row in enumerate(spec.mandate) if row[1] == "Class B Notes")
    spec.mandate[place][2] = "TBC"
    found = [f for f in findings(spec) if f[1] == "Mandate"]
    problem = (
        "the capital structure row Class B Notes 'TBC' cannot be read as an amount; not "
        "coerced, so the total is not compared with the tranches' sum"
    )
    assert [(f[2], f[3]) for f in found] == [(f"row {place + 1}", problem)]


def test_an_unread_collateral_amount_is_reported():
    spec = synth.clean()
    spec.mandate.insert(-1, ["Capital Structure", "Collateral Par", "#N/A N/A", ""])
    problems = [f[3] for f in findings(spec) if f[1] == "Mandate"]
    assert len(problems) == 1
    assert "Collateral Par '#N/A N/A' cannot be read" in problems[0]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("Currency", "USD"),
        ("Reinvestment Period End", "15-Jan-2029"),
        ("Reinvestment Period", "15-Mar-2025 to 15-Mar-2027"),
        ("Rating Agencies", "Moody's / S&P"),
        ("Collateral Manager", "Example Manager LLP (fictional)"),
        ("Notes Currency", "USD"),
        ("Facility Agent", "Example Bank (fictional)"),
        ("Class A Payment Dates", "Quarterly"),
    ],
)
def test_a_capital_structure_row_that_is_not_an_amount_changes_nothing(field, value):
    spec = synth.clean()
    spec.mandate.insert(3, ["Capital Structure", field, value, ""])
    assert findings(spec) == []
    total = next(row for row in spec.mandate if row[1] == "Total Liabilities + Equity")
    total[2] = "$90,000,000"
    assert any("is not its 7 tranches' sum" in f[3] for f in findings(spec))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("Class B Notes", "SOFR + 190bps"),
        ("Class A-1 (AAA/Aaa)", "see schedule"),
        ("Class X", ""),
        ("Class A-2 Notes due 2038", "TBC"),
        ("Subordinated Notes (Equity)", "—"),
        ("Term Loan B", "15-Jan-2029"),
        ("Senior Revolving Facility", "n/a"),
        ("A-3", "#N/A N/A"),
        ("A-3", "$10.000.000"),
        ("A-3", "USD ~5,000,000"),
        ("A-3", "10.000.000"),
    ],
)
def test_a_missing_tranche_amount_is_reported_and_stops_the_sum_check(field, value):
    spec = synth.clean()
    spec.mandate.insert(3, ["Capital Structure", field, value, ""])
    total = next(row for row in spec.mandate if row[1] == "Total Liabilities + Equity")
    total[2] = "$99,000,000"
    problems = [f[3] for f in findings(spec) if f[1] == "Mandate"]
    assert len(problems) == 1, problems
    assert "cannot be read as an amount" in problems[0]


@pytest.mark.parametrize("at", ["before the total", "after the total"])
@pytest.mark.parametrize(
    ("field", "value"),
    [("Total (% of capital)", "100%"), ("Class A-1 Notes (% of total)", "40.0%")],
)
def test_a_percentage_row_beside_a_money_total_changes_nothing(field, value, at):
    spec = synth.clean()
    place = next(i for i, row in enumerate(spec.mandate) if row[1] == "Total Liabilities + Equity")
    spec.mandate.insert(place + (at == "after the total"), ["Capital Structure", field, value, ""])
    assert findings(spec) == []
    total = next(row for row in spec.mandate if row[1] == "Total Liabilities + Equity")
    total[2] = "$90,000,000"
    problems = [f[3] for f in findings(spec) if f[1] == "Mandate"]
    assert any("is not its 7 tranches' sum" in p for p in problems), problems
    assert not any("cannot be read" in p for p in problems), problems


def test_a_percent_of_total_tranche_row_with_no_total_row_is_not_reported():
    spec = synth.clean()
    spec.mandate = [row for row in spec.mandate if row[1] != "Total Liabilities + Equity"]
    spec.mandate.insert(3, ["Capital Structure", "Class A-1 Notes (% of total)", "40.0%", ""])
    assert [f for f in findings(spec) if f[1] == "Mandate"] == []


def test_a_total_given_only_as_a_percentage_is_still_reported():
    spec = synth.clean()
    place = next(i for i, row in enumerate(spec.mandate) if row[1] == "Total Liabilities + Equity")
    spec.mandate[place] = ["Capital Structure", "Total (% of capital)", "100%", ""]
    found = [f for f in findings(spec) if f[1] == "Mandate"]
    problem = (
        "the capital structure row Total (% of capital) '100%' cannot be read as an amount; not "
        "coerced, so neither the tranches' sum nor the collateral is checked against it"
    )
    assert [(f[2], f[3]) for f in found] == [(f"row {place + 1}", problem)]
