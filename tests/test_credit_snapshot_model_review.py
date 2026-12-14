"""Answer keys added after the C3 reviews (rulings RC21 to RC30, `.superpowers/sdd/credit-snapshot-
redesign/rulings-C.md`). SYNTHETIC: each case is one of the invented interim Northbridge handoffs
(`credit_snapshot_case.MODEL_CASES`) with the fixture rows named below added, or a column
relabelled,
as the review probes did. Every expected figure is worked by hand in
`tests/fixtures/credit_snapshot/expected_workings.md` section 13.9 and repeated in the comments
here; none comes from running the projection. The projection is `credit_snapshot_model.project`
(see `test_credit_snapshot_model.py` for its contract). Each test is written to fail against the
C3 projection of commit a07bed1b1 and to pass once the ruling is built.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from decimal import Decimal as D

import credit_snapshot_case as cs
import pytest
from test_credit_snapshot_model import NAMED, NAMED_ADJUSTED

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_model as model
from deploy_workflow import credit_snapshot_model_blocks as model_blocks
from deploy_workflow import credit_snapshot_trailing as tr

FORECAST = "### Forecast inputs (machine-readable)"
GAP = snap.GAP


class Built:
    """One case projected: `found` and `axis` as the writer gives them, `blocks` and `cells`."""

    def __init__(self, name, tmp_path, edit=None, relabel=None, drop=()):
        case = cs.MODEL_CASES[name]
        if edit is not None:
            path = tmp_path / "CP-1.md"
            path.write_text(edit(case.handoffs["CP-1"].read_text("utf-8")), encoding="utf-8")
            case = replace(case, handoffs={**case.handoffs, "CP-1": path})
        built = cs.build_case(tmp_path / "run", case)
        self.snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
        found = {k: v for k, v in model_blocks._blocks(self.snapshot).items() if k[0] == "Model"}
        found = {
            k: replace(
                b,
                cells=tuple(
                    replace(c, column=(relabel or {}).get(c.column, c.column))
                    for c in b.cells
                    if c.column not in drop
                ),
            )
            for k, b in found.items()
        }
        self.found = found
        self.axis = model_blocks._model_periods(found)
        self.named = NAMED if name == "interim" else NAMED_ADJUSTED
        self.blocks = self.project(found)
        self.cells = {(b.name, c.row, c.column): c for b in self.blocks for c in b.cells}

    def project(self, found):
        return model.project(found, self.axis, self.named, self.snapshot.bridge_classifications)

    def cell(self, block, row, column):
        return self.cells[block, row, column]

    def rows(self, block):
        found = next((b for b in self.blocks if b.name == block), None)
        return list(dict.fromkeys(c.row for c in found.cells)) if found else []


def add_before_forecast(*tables):
    return lambda text: text.replace(FORECAST, "".join(tables) + FORECAST, 1)


def figure(got, kind, text):
    assert (got.kind, got.text) == (kind, text), (got.row, got.column, got.kind, got.text)


def computed(got, value, *used):
    assert got.kind == snap.COMPUTED and D(got.text) == D(value), (got.row, got.column, got.text)
    if used:
        assert got.written == "; ".join(" > ".join(u) for u in used), got.written


def gap(got, reason):
    assert (got.kind, got.text, got.written) == (GAP, "–", reason), (got.row, got.column, got.text)


# --- RC21: the T4.9 calculation register ----------------------------------------------------------

T49_HEAD = (
    "### T4.9 Calculation register\n\n"
    "| Metric Name | Formula | Numerator Value | Numerator Source | Denominator Value | "
    "Denominator Source | Period | Currency | Unit | Calculated Value | Calculation Status | "
    "Evidence Quality Tier | Limitations |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
)


def t49_row(row):
    name, formula, num, den, period, value, status = row
    return (
        f"| {name} | {formula} | {num} | p38 | {den} | p41 | {period} | GBP | GBP millions | "
        f"{value} | {status} | 1 | Synthetic. |\n"
    )


OK = "Calculated"
T49_ROWS = (
    ("Total debt / EBITDA", "Debt / reported EBITDA", "1450.0", "308.0", "FY2025", "4.71", OK),
    ("Net debt / EBITDA", "Net debt / reported EBITDA", "1275.7", "308.0", "FY2025", "4.14", OK),
    ("EBITDA / cash interest", "Reported EBITDA / interest", "308.0", "66.0", "FY2025", "4.67", OK),
    ("Total debt / adjusted EBITDA", "Debt / adj. EBITDA", "1450.0", "340.0", "FY2025", "4.26", OK),
    ("FFO / debt", "FFO / carrying debt", "280.0", "1450.0", "FY2025", "0.19", OK),
    ("Total debt / EBITDA", "Debt / reported EBITDA", "1380.0", "292.0", "FY2024", "4.73", OK),
    ("EBITDA / cash interest", "Reported EBITDA / interest", "292.0", "–", "FY2024",
     "Not calculable: no FY2024 cash interest", "Not Calculable"),
)  # fmt: skip
T49 = T49_HEAD + "".join(t49_row(r) for r in T49_ROWS) + "\n"


def test_t49_fixed_metrics_beat_computed_figures_where_their_basis_is_adj_ebitda(tmp_path):
    """RC21, case `interim` (no EBITDA (Adjusted) row: reported EBITDA is Adj. EBITDA, CS-R8 case
    1). The register's reported-basis figures are the fixed rows' written figures (CS-R7: written
    beats computed): Total leverage FY2025 4.71 (computed 1,450.0 / 308.0 = 4.707792), Net leverage
    FY2025 4.14 (computed 1,275.7 / 308.0 = 4.141883), Interest cover FY2025 4.67 (computed
    308.0 / 66.0 = 4.666667), Total leverage FY2024 4.73 (computed 1,380.0 / 292.0 = 4.726027).
    FY2024 `EBITDA / cash interest` states no figure, so Interest cover FY2024 stays computed,
    292.0 / 62.0 = 4.709677, and Net leverage FY2024 (no register row) stays 1,231.0 / 292.0 =
    4.215753. The other rows go to As reported as written: `FFO / debt` 0.19 and the
    adjusted-basis `Total debt / adjusted EBITDA` 4.26 (no Adj. EBITDA on that basis here); the
    three placed metrics are not repeated there."""
    run = Built("interim", tmp_path, add_before_forecast(T49))
    figure(run.cell("Credit metrics", "Total leverage", "FY2025"), snap.COPIED, "4.71")
    figure(run.cell("Credit metrics", "Net leverage", "FY2025"), snap.COPIED, "4.14")
    figure(run.cell("Credit metrics", "Interest cover", "FY2025"), snap.COPIED, "4.67")
    figure(run.cell("Credit metrics", "Total leverage", "FY2024"), snap.COPIED, "4.73")
    computed(run.cell("Credit metrics", "Interest cover", "FY2024"), "4.709677")
    computed(run.cell("Credit metrics", "Net leverage", "FY2024"), "4.215753")
    figure(run.cell("As reported", "FFO / debt", "FY2025"), snap.COPIED, "0.19")
    figure(run.cell("As reported", "Total debt / adjusted EBITDA", "FY2025"), snap.COPIED, "4.26")
    for placed in ("Total debt / EBITDA", "Net debt / EBITDA"):
        assert (("As reported", placed, "FY2025")) not in run.cells, placed


def test_t49_figures_on_another_ebitda_basis_are_kept_as_reported_not_placed(tmp_path):
    """RC21 with CS-R8: in case `interim_adjusted` the register's `Total debt / EBITDA` is on
    reported EBITDA, not on Adj. EBITDA, so Total leverage FY2025 stays computed (1,450.0 / 332.0
    = 4.367470) and the register's 4.71 is drawn under As reported with the other rows."""
    run = Built("interim_adjusted", tmp_path, add_before_forecast(T49))
    computed(run.cell("Credit metrics", "Total leverage", "FY2025"), "4.367470")
    figure(run.cell("As reported", "Total debt / EBITDA", "FY2025"), snap.COPIED, "4.71")
    figure(run.cell("As reported", "FFO / debt", "FY2025"), snap.COPIED, "0.19")


# --- RC29: the T4.17 perioded add-back register ---------------------------------------------------

T417 = (
    "### T4.14 Model Period Register\n\n"
    "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date | currency | "
    "unit |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
    "| fy24 | 2024 |  | FY | 2024-01-01 | 2024-12-31 | GBP | millions |\n\n"
    "### T4.17 Adjusted EBITDA Bridge\n\n"
    "| addback_id | addback_label | addback_classification | realization_status | display_priority "
    "| period_id | value | status | source_definition | source_id | source_locator |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    "| AB-1 | Restructuring costs | addback | realised | 1 | fy24 | 22.0 | rep | P | s | p.2 |\n"
    "| AB-2 | Run-rate synergies | addback | realised | 2 | fy24 | 6.0 | rep | S | s | p.2 |\n"
    "| AB-3 | Pro forma acquisition EBITDA | addback | realised | 3 | fy24 | 4.0 | rep | A | s |"
    " p.2 |\n\n"
)  # fmt: skip


def test_a_perioded_bridge_register_gives_adj_ebitda_in_a_second_column(tmp_path):
    """RC29, CS-R8 case 3, RC3. FY2024 has a register with all three add-backs, classified by
    CP-1D (AB-1 and AB-3 realised, AB-2 unrealised); 292.0 + 22.0 + 6.0 + 4.0 = 324.0 is that
    year's EBITDA (Adjusted). Add-back rows carry the amounts: 22.0, 4.0, 6.0. Adjustments =
    22.0 + 4.0 = 26.0. Adj. EBITDA = Structuring 324.0 - unrealised 6.0 = 318.0 (= 292.0 + 26.0).
    Margin 318.0 / 1,180.0 = 0.269492; LTM Adj. EBITDA FY2024 = its own 318.0; Total leverage
    1,380.0 / 318.0 = 4.339623; FY2025 YoY 332.0 / 318.0 - 1 = 0.044025. A quarter column still
    needs the split."""
    run = Built("interim_adjusted", tmp_path, add_before_forecast(T417))
    figure(run.cell("Income statement", "Restructuring costs", "FY2024"), snap.COPIED, "22.0")
    figure(
        run.cell("Income statement", "Pro forma acquisition EBITDA", "FY2024"), snap.COPIED, "4.0"
    )
    figure(run.cell("Income statement", "Run-rate synergies", "FY2024"), snap.COPIED, "6.0")
    computed(
        run.cell("Income statement", "Adjustments", "FY2024"), "26.0",
        ("Income statement", "Restructuring costs", "FY2024"),
        ("Income statement", "Pro forma acquisition EBITDA", "FY2024"),
    )  # fmt: skip
    computed(
        run.cell("Income statement", "Adj. EBITDA", "FY2024"), "318.0",
        ("Income statement", "Structuring EBITDA", "FY2024"),
        ("Income statement", "Run-rate synergies", "FY2024"),
    )  # fmt: skip
    computed(run.cell("Income statement", "Adj. EBITDA margin", "FY2024"), "0.269492")
    computed(run.cell("Credit metrics", "LTM Adj. EBITDA", "FY2024"), "318.0")
    computed(run.cell("Credit metrics", "Total leverage", "FY2024"), "4.339623")
    computed(run.cell("Income statement", "Adj. EBITDA YoY", "FY2025"), "0.044025")
    computed(run.cell("Income statement", "Adj. EBITDA", "FY2025"), "332.0")  # the bridge's year
    gap(run.cell("Income statement", "Adj. EBITDA", "Q4 2024"), tr.NEEDS_SPLIT)


# --- RC22: issuer rows that share a fixed row's name ----------------------------------------------

FACILITY = (
    "| Total debt | Term loan | loan | 100.0 | 100.0 | 100.0 | Not applicable: term loan | "
    "First lien | Senior secured | GBP | SOFR + 3.75% | 2031-03-31 | NBG_interim_2025.pdf, p83 |\n"
)
KPI = (
    "### T4.10 Operating KPIs\n\n| KPI | FY2025 | Unit | Basis | Source |\n"
    "| --- | --- | --- | --- | --- |\n| Net leverage | 3.90 | multiple | Reported | p.4 |\n\n"
)


def with_colliding_issuer_rows(text):
    anchor = "| 4.50% Senior Notes 2030 |"
    start = text.index(anchor)
    end = text.index("\n", start) + 1
    text = text[:end] + FACILITY + text[end:]
    return add_before_forecast(KPI)(text)


def test_an_issuer_row_named_like_a_fixed_row_is_kept_apart_with_its_kind(tmp_path):
    """RC22. A facility named `Total debt` and an Operating KPI named `Net leverage`: each is its
    own row, `Total debt (facility)` and `Net leverage (KPI)`; the fixed rows keep their figures
    (Total debt FY2025 `1,450.0` copied; Net leverage FY2025 computed 1,275.7 / 308.0 = 4.141883
    from the written net debt); every row is unique in its section and has one cell per period."""
    run = Built("interim", tmp_path, with_colliding_issuer_rows)
    figure(run.cell("Balance sheet", "Total debt (facility)", "FY2025"), snap.COPIED, "100.0")
    figure(run.cell("Balance sheet", "Total debt", "FY2025"), snap.COPIED, "1,450.0")
    figure(run.cell("Credit metrics", "Net leverage (KPI)", "FY2025"), snap.COPIED, "3.90")
    computed(
        run.cell("Credit metrics", "Net leverage", "FY2025"), "4.141883",
        ("Balance sheet", "Net debt", "FY2025"), ("Credit metrics", "LTM Adj. EBITDA", "FY2025"),
    )  # fmt: skip
    facilities = run.rows("Balance sheet")
    assert facilities.index("4.50% Senior Notes 2030") + 1 == facilities.index(
        "Total debt (facility)"
    )
    credit = run.rows("Credit metrics")
    assert credit.index("Capex to revenue") < credit.index("Net leverage (KPI)")
    assert credit.index("Net leverage (KPI)") < credit.index("LTM Structuring EBITDA")
    for block in run.blocks:
        keys = Counter((c.row, c.column) for c in block.cells)
        assert [k for k, n in keys.items() if n > 1] == [], block.name


# --- RC23: facilities on an interim as-of run -----------------------------------------------------


def set_cells(text, row, values):
    """The line-item table row `row` with the cells of the named period columns replaced."""
    lines = text.splitlines()
    at = next(i for i, ln in enumerate(lines) if ln.startswith(f"| {row} |"))
    header = next(ln for ln in reversed(lines[:at]) if ln.startswith("| Line item |"))
    names = [h.strip() for h in header.strip("|").split("|")]
    cells = [c.strip() for c in lines[at].strip("|").split("|")]
    for column, value in values.items():
        cells[names.index(column)] = value
    lines[at] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) + "\n"


FACILITY_ROWS = ("Term Loan B", "4.50% Senior Notes 2030", "Revolver size", "Revolver margin")
QUARTERS = {f"Q{q} {y}" for q in (1, 2, 3, 4) for y in (2024, 2025)}
LATEST = {"Q4 2025", "FY2025", "LTM FY2025"}


def principals_only_in(run, column):
    """Principals, revolver size and margin sit in `column`; every other column says so."""
    figure(run.cell("Balance sheet", "Term Loan B", column), snap.COPIED, "600.0")
    figure(run.cell("Balance sheet", "4.50% Senior Notes 2030", column), snap.COPIED, "350.0")
    figure(run.cell("Balance sheet", "Revolver size", column), snap.COPIED, "150.0")
    figure(run.cell("Balance sheet", "Revolver margin", column), snap.COPIED, "SONIA + 2.50%")
    gap(run.cell("Balance sheet", "Revolving Credit Facility", column), tr.NOT_IN_HANDOFF)
    for row in FACILITY_ROWS:
        for other in run.axis.periods:
            if other != column:
                gap(run.cell("Balance sheet", row, other), tr.LATEST_ONLY)


def test_at_equal_dates_the_facilities_prefer_the_ytd_column_to_the_quarter(tmp_path):
    """RC23b. A run as of 2025-09-30 (Q4 2025, FY2025 and LTM removed; the instrument table is at
    that balance date): `Q3 2025` and `9M 2025` both end on it, and at equal dates the order is
    fiscal year, then YTD, then quarter, so the principals (600.0, 350.0), revolver size 150.0 and
    margin sit in `9M 2025`, not `Q3 2025` and not `FY2024`."""
    principals_only_in(Built("interim", tmp_path, drop=LATEST), "9M 2025")


def test_facilities_of_a_nine_month_reporter_sit_in_the_column_ending_on_the_balance_date(tmp_path):
    """RC23b (A): no discrete quarters, as of 2025-09-30: the columns are `9M 2025`, `9M 2024`,
    `FY2023`, `FY2024` (and the forecasts). The principals sit in `9M 2025`, the column ending on
    the balance date, not in `FY2024`."""
    principals_only_in(
        Built("interim", tmp_path, drop=QUARTERS | {"FY2025", "LTM FY2025"}), "9M 2025"
    )


def test_the_facility_column_does_not_depend_on_the_latest_total_debt_figure(tmp_path):
    """RC23b (B): the latest Total Debt cells (`Q3 2025` and `9M 2025`) are `Not supplied`; the
    column is still chosen by date: `9M 2025`, never an earlier balance date such as `Q2 2025`."""
    unsupplied = {c: "Not supplied: not printed at the quarter end" for c in ("Q3 2025", "9M 2025")}
    run = Built("interim", tmp_path, lambda t: set_cells(t, "Total Debt", unsupplied), drop=LATEST)
    gap(run.cell("Balance sheet", "Total debt", "9M 2025"), tr.NOT_IN_HANDOFF)
    principals_only_in(run, "9M 2025")


def test_the_facility_column_is_chosen_by_date_when_no_column_holds_total_debt(tmp_path):
    """RC23b (C): `Total debt` is written twice with different figures in every column (stated
    twice, RC25), so no column holds one. The latest printed end is 2025-12-31 (`Q4 2025`,
    `FY2025`, `LTM FY2025`): the fiscal year is preferred, so the principals sit in `FY2025`."""

    def twice(text):
        lines = text.splitlines()
        at = next(i for i, ln in enumerate(lines) if ln.startswith("| Total Debt |"))
        cells = [c.strip() for c in lines[at].strip("|").split("|")]
        other = ["Total debt"] + [
            f"{D(c.replace(',', '')) + 1:,.1f}" if re.fullmatch(r"[0-9,]+\.[0-9]", c) else c
            for c in cells[1:]
        ]
        lines.insert(at + 1, "| " + " | ".join(other) + " |")
        return "\n".join(lines) + "\n"

    run = Built("interim", tmp_path, twice)
    gap(run.cell("Balance sheet", "Total debt", "FY2025"), tr.STATED_TWICE)
    principals_only_in(run, "FY2025")


# --- RC24: one unit, two spellings ----------------------------------------------------------------


def in_us_dollars(text):
    text = text.replace("GBP millions", "USD millions")
    return text.replace("| USD millions | Carrying value", "| US$m | Carrying value")


def test_us_dollar_m_and_usd_millions_are_one_unit(tmp_path):
    """RC24. The statements say `USD millions`, the Net debt table `US$m`: one unit. Net leverage
    FY2024 reads the written net debt, 1,231.0 / 292.0 = 4.215753, not `the figures are in
    different units`; FY2025 is 1,275.7 / 308.0 = 4.141883."""
    run = Built("interim", tmp_path, in_us_dollars)
    computed(run.cell("Credit metrics", "Net leverage", "FY2024"), "4.215753")
    computed(run.cell("Credit metrics", "Net leverage", "FY2025"), "4.141883")


# --- RC25: the same line seen twice is one statement ----------------------------------------------


def test_a_row_written_once_in_another_case_is_not_stated_twice(tmp_path):
    """RC25. The handoff writes the method's fixed labels in other case (`Total debt`, `Cash &
    equivalents`), once each. The canonical reader and the source-financials reader both carry the
    one line; it is one statement: Total debt FY2025 `1,450.0`, Cash FY2025 `174.3`."""

    def recased(text):
        return text.replace("| Total Debt |", "| Total debt |").replace(
            "| Cash & Equivalents |", "| Cash & equivalents |"
        )

    run = Built("interim", tmp_path, recased)
    run.named = {
        **NAMED,
        "debt": ("Total debt", "FY2025"),
        "cash": ("Cash & equivalents", "FY2025"),
    }
    cells = {(b.name, c.row, c.column): c for b in run.project(run.found) for c in b.cells}
    figure(cells["Balance sheet", "Total debt", "FY2025"], snap.COPIED, "1,450.0")
    figure(cells["Balance sheet", "Cash", "FY2025"], snap.COPIED, "174.3")


def test_a_genuinely_different_second_line_is_still_stated_twice(tmp_path):
    """RC25's other half: a second T4.6 line `Total debt` with other figures than `Total Debt` is
    two statements."""

    def twice(text):
        line = next(ln for ln in text.splitlines() if ln.startswith("| Total Debt |"))
        other = line.replace("| Total Debt |", "| Total debt |").replace("1,450.0", "1,451.0")
        return text.replace(line, line + "\n" + other, 1)

    run = Built("interim", tmp_path, twice)
    gap(run.cell("Balance sheet", "Total debt", "FY2025"), tr.STATED_TWICE)


# --- RC26: expense signs --------------------------------------------------------------------------


def test_sg_and_a_and_d_and_a_written_negative_give_the_same_ratios(tmp_path):
    """RC26. SG&A and D&A as outflows written `-174.0` and `-84.0`: SG&A to revenue FY2025 =
    |-174.0| / 1,260.0 = 0.138095 and D&A to revenue FY2025 = |-84.0| / 1,260.0 = 0.066667, as when
    written positive."""
    run = Built("interim", tmp_path)
    flipped = {}
    for key, block in run.found.items():
        flipped[key] = replace(
            block,
            cells=tuple(
                replace(c, text="-" + c.text)
                if c.row in {"SG&A", "D&A"}
                and c.kind == snap.COPIED
                and re.fullmatch(r"[0-9.,]+", c.text)
                else c
                for c in block.cells
            ),
        )
    cells = {(b.name, c.row, c.column): c for b in run.project(flipped) for c in b.cells}
    computed(cells["Credit metrics", "SG&A to revenue", "FY2025"], "0.138095")
    computed(cells["Credit metrics", "D&A to revenue", "FY2025"], "0.066667")
    figure(cells["Income statement", "D&A", "FY2025"], snap.COPIED, "-84.0")  # sign as written


# --- RC27: an Adjusted row with no figure ---------------------------------------------------------


def adjusted_row_not_supplied(columns):
    def edit(text):
        lines = text.splitlines()
        header = next(ln for ln in lines if ln.startswith("| Line item |"))
        names = [h.strip() for h in header.strip("|").split("|")]
        at = next(i for i, ln in enumerate(lines) if ln.startswith("| EBITDA (Adjusted) |"))
        cells = [c.strip() for c in lines[at].strip("|").split("|")]
        for column in columns:
            cells[names.index(column)] = "Not supplied: not stated"
        lines[at] = "| " + " | ".join(cells) + " |"
        return "\n".join(lines) + "\n"

    return edit


def test_a_column_without_an_adjusted_figure_needs_the_split_when_the_issuer_has_add_backs(
    tmp_path,
):
    """RC27b, CS-R8. `interim_adjusted` has add-backs (the FY2025 bridge), so a column whose
    `EBITDA (Adjusted)` cell is `Not supplied` is not CS-R8 case 1: FY2023 and FY2024 Adj. EBITDA,
    and Total leverage there, read `needs the add-back split for this period` (not 280.0 and
    292.0, not 1,350.0 / 280.0 = 4.821429 nor 1,380.0 / 292.0 = 4.726027). FY2025 stays 332.0."""
    run = Built("interim_adjusted", tmp_path, adjusted_row_not_supplied(["FY2023", "FY2024"]))
    for column in ("FY2023", "FY2024"):
        gap(run.cell("Income statement", "Adj. EBITDA", column), tr.NEEDS_SPLIT)
        gap(run.cell("Credit metrics", "Total leverage", column), tr.NEEDS_SPLIT)
    computed(run.cell("Income statement", "Adj. EBITDA", "FY2025"), "332.0")


def test_quarterly_cells_not_supplied_beside_a_bridge_do_not_become_reported_ebitda(tmp_path):
    """RC27b, the review's shape: the issuer states adjusted EBITDA for the year columns and
    writes the eight quarterly cells `Not supplied`, with the FY2025 bridge. Those quarters still
    have add-backs: Q4 2025 Adj. EBITDA, LTM Adj. EBITDA and Total leverage read `needs the
    add-back split for this period`, not the reported-EBITDA figures (1,450.0 / 308.0 =
    4.707792)."""
    run = Built("interim_adjusted", tmp_path, adjusted_row_not_supplied(sorted(QUARTERS)))
    for block, row in (
        ("Income statement", "Adj. EBITDA"),
        ("Credit metrics", "LTM Adj. EBITDA"),
        ("Credit metrics", "Total leverage"),
    ):
        gap(run.cell(block, row, "Q4 2025"), tr.NEEDS_SPLIT)
    computed(run.cell("Income statement", "Adj. EBITDA", "FY2025"), "332.0")


def test_an_adjusted_row_with_no_figure_anywhere_and_no_add_backs_states_none(tmp_path):
    """RC27b at its limit: an issuer with no bridge and no register whose `EBITDA (Adjusted)` row
    is `Not supplied` in every column has no add-backs (CS-R8 case 1): Adj. EBITDA FY2025 =
    308.0 and Total leverage FY2025 = 1,450.0 / 308.0 = 4.707792 (case `interim` with the row
    added)."""
    every = sorted(QUARTERS) + ["9M 2025", "9M 2024", "FY2023", "FY2024", "FY2025"]

    def with_empty_adjusted_row(text):
        line = next(ln for ln in text.splitlines() if ln.startswith("| EBITDA (Reported) |"))
        cells = line.strip("|").split("|")
        row = ["EBITDA (Adjusted)"] + ["Not supplied: no adjusted EBITDA"] * 13 + cells[14:]
        return text.replace(line, line + "\n| " + " | ".join(c.strip() for c in row) + " |", 1)

    run = Built("interim", tmp_path, with_empty_adjusted_row)
    assert len(every) == 13
    computed(run.cell("Income statement", "Adj. EBITDA", "FY2025"), "308.0")
    computed(run.cell("Credit metrics", "Total leverage", "FY2025"), "4.707792")


# --- RC28: printed period dates -------------------------------------------------------------------


def dates_that_skip_a_quarter(text):
    for label, old, new in (
        ("Q2 2025", "| 2025-04-01 | 2025-06-30 |", "| 2025-07-01 | 2025-09-30 |"),
        ("Q3 2025", "| 2025-07-01 | 2025-09-30 |", "| 2025-10-01 | 2025-12-31 |"),
        ("Q4 2025", "| 2025-10-01 | 2025-12-31 |", "| 2026-01-01 | 2026-03-31 |"),
    ):
        text = text.replace(f"| {label} {old}", f"| {label} {new}", 1)
    return text


def test_printed_dates_that_skip_a_quarter_while_the_labels_run_on_are_not_consecutive(tmp_path):
    """RC28. The Period dates table prints Q2 2025 as ending 2025-09-30, Q3 2025 2025-12-31 and Q4
    2025 2026-03-31 (the labels still run Q1, Q2, Q3, Q4). Q4 2025's window ends 2025-03-31,
    2025-09-30, 2025-12-31, 2026-03-31: the first step is six months, so LTM Adj. EBITDA and Total
    leverage for Q4 2025 are `the four quarters are not consecutive`. Q1 2025's window (2024-06-30,
    09-30, 12-31, 2025-03-31) is unaffected: 72.0 + 74.0 + 76.0 + 74.0 = 296.0."""
    run = Built("interim", tmp_path, dates_that_skip_a_quarter)
    computed(run.cell("Credit metrics", "LTM Adj. EBITDA", "Q1 2025"), "296.0")
    gap(run.cell("Credit metrics", "LTM Adj. EBITDA", "Q4 2025"), tr.NOT_CONSECUTIVE)
    gap(run.cell("Credit metrics", "Total leverage", "Q4 2025"), tr.NOT_CONSECUTIVE)


# --- RC30: a header the period parser cannot read -------------------------------------------------

UNREADABLE = "the period could not be read"


def test_a_quarter_header_the_axis_accepts_but_the_period_parser_cannot_read_holds_no_metric(
    tmp_path,
):
    """RC30. The headers `4Q25` and `2Q25` are quarters to the axis but not to the period parser:
    their trailing and ratio cells are gaps `the period could not be read`, never the single
    quarter's own figure as an 'LTM' (80.0 and 76.0) and leverage ~4x (1,450.0 / 80.0 = 18.125)."""
    mapping = {"Q4 2025": "4Q25", "Q2 2025": "2Q25"}
    run = Built("interim", tmp_path, relabel=mapping)
    for column in ("4Q25", "2Q25"):
        for row in ("LTM Adj. EBITDA", "Total leverage", "Interest cover"):
            gap(run.cell("Credit metrics", row, column), UNREADABLE)


@pytest.mark.parametrize("name", sorted(cs.MODEL_CASES))
def test_the_review_cases_build(name, tmp_path):
    assert Built(name, tmp_path).cells


# --- RC29b: the bridge and the register are merged by add-back id ---------------------------------


def t417_for_fy25(labels, amounts):
    rows = "".join(
        f"| {i} | {label} | addback | realised | {n} | fy25 | {amount} | rep | D | s | p.2 |\n"
        for n, (i, label, amount) in enumerate(
            zip(("AB-1", "AB-2", "AB-3"), labels, amounts, strict=True), 1
        )
    )
    return (
        "### T4.14 Model Period Register\n\n"
        "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date | "
        "currency | unit |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| fy25 | 2025 |  | FY | 2025-01-01 | 2025-12-31 | GBP | millions |\n\n"
        "### T4.17 Adjusted EBITDA Bridge\n\n"
        "| addback_id | addback_label | addback_classification | realization_status | "
        "display_priority | period_id | value | status | source_definition | source_id | "
        "source_locator |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        + rows
        + "\n"
    )


SHORT_LABELS = ("Restructuring", "Synergies", "Acquisition EBITDA")
BRIDGE_LABELS = ("Restructuring costs", "Run-rate synergies", "Pro forma acquisition EBITDA")


@pytest.mark.parametrize("labels", [SHORT_LABELS, BRIDGE_LABELS], ids=["reworded", "same"])
def test_a_register_with_the_bridges_ids_is_not_counted_twice(tmp_path, labels):
    """RC29b. The FY2025 bridge (AB-1 20.0 and AB-3 4.0 realised, AB-2 8.0 unrealised, from 308.0
    to 340.0) and a T4.17 register for FY2025 with the same ids and amounts, worded differently or
    the same: one add-back per id, so Adjustments = 20.0 + 4.0 = 24.0 and Adj. EBITDA = 340.0 -
    8.0 = 332.0 (= 308.0 + 24.0); the reconcile check 308.0 + 24.0 + 8.0 = 340.0 holds. The rows
    are the bridge's: the register's shorter labels are not rows."""
    table = t417_for_fy25(labels, ("20.0", "8.0", "4.0"))
    run = Built("interim_adjusted", tmp_path, add_before_forecast(table))
    computed(run.cell("Income statement", "Adjustments", "FY2025"), "24.0")
    computed(run.cell("Income statement", "Adj. EBITDA", "FY2025"), "332.0")
    rows = run.rows("Income statement")
    assert rows[rows.index("EBITDA") + 1 : rows.index("Adjustments")] == [
        "Restructuring costs",
        "Pro forma acquisition EBITDA",
    ]
    assert [r for r in rows if r in SHORT_LABELS] == []
    assert rows.count("Run-rate synergies") == 1


def test_a_register_amount_that_differs_from_the_bridges_gives_the_reconciliation_reason(tmp_path):
    """RC29b: AB-1 is 20.0 on the bridge and 21.0 on the register: the same add-back with two
    amounts. Reported 308.0 plus the add-backs does not equal Structuring 340.0 on both readings,
    so Adj. EBITDA FY2025 is `–` with the reader's reason `bridge boundaries or signed amounts do
    not reconcile`."""
    table = t417_for_fy25(BRIDGE_LABELS, ("21.0", "8.0", "4.0"))
    run = Built("interim_adjusted", tmp_path, add_before_forecast(table))
    gap(run.cell("Income statement", "Adj. EBITDA", "FY2025"), snap.BRIDGE_RECONCILIATION_GAP)


def t417_for_fy24(rows):
    """The T4.17 register for FY2024 from `(id, label, amount)` rows."""
    body = "".join(
        f"| {i} | {label} | addback | realised | {n} | fy24 | {amount} | rep | D | s | p.2 |\n"
        for n, (i, label, amount) in enumerate(rows, 1)
    )
    return (
        "### T4.14 Model Period Register\n\n"
        "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date | "
        "currency | unit |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| fy24 | 2024 |  | FY | 2024-01-01 | 2024-12-31 | GBP | millions |\n\n"
        "### T4.17 Adjusted EBITDA Bridge\n\n"
        "| addback_id | addback_label | addback_classification | realization_status | "
        "display_priority | period_id | value | status | source_definition | source_id | "
        "source_locator |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        + body
        + "\n"
    )


@pytest.mark.parametrize("ids", [("ab-1", "ab-2", "ab-3"), ("AB1", "AB2", "AB3")])
def test_register_add_backs_without_an_ab_n_id_each_keep_their_own_row(tmp_path, ids):
    """Round 3. A register whose ids are not `AB-<n>` (`ab-1`, `AB1`) identifies no add-back, so
    its three FY2024 rows (22.0, 6.0, 4.0) are three unclassified add-backs, each on its own row
    with its own amount; none overwrites another. Without a classification the split is not
    known: FY2024 Adjustments and Adj. EBITDA are `needs the split`. FY2025 is the bridge's:
    Adjustments 20.0 + 4.0 = 24.0, Adj. EBITDA 340.0 - 8.0 = 332.0."""
    rows = zip(ids, BRIDGE_LABELS, ("22.0", "6.0", "4.0"), strict=True)
    run = Built("interim_adjusted", tmp_path, add_before_forecast(t417_for_fy24(rows)))
    income = "Income statement"
    figure(run.cell(income, "Restructuring costs (unclassified)", "FY2024"), snap.COPIED, "22.0")
    figure(run.cell(income, "Run-rate synergies (unclassified)", "FY2024"), snap.COPIED, "6.0")
    figure(
        run.cell(income, "Pro forma acquisition EBITDA (unclassified)", "FY2024"),
        snap.COPIED,
        "4.0",
    )
    gap(run.cell(income, "Adjustments", "FY2024"), tr.NEEDS_SPLIT)
    gap(run.cell(income, "Adj. EBITDA", "FY2024"), tr.NEEDS_SPLIT)
    computed(run.cell(income, "Adjustments", "FY2025"), "24.0")
    computed(run.cell(income, "Adj. EBITDA", "FY2025"), "332.0")
    figure(run.cell(income, "Restructuring costs", "FY2025"), snap.COPIED, "20.0")
    figure(run.cell(income, "Run-rate synergies", "FY2025"), snap.COPIED, "8.0")


def test_a_second_register_row_with_the_same_id_in_a_period_keeps_its_own_row(tmp_path):
    """Round 3. AB-1 is written twice for FY2024 (Restructuring costs 22.0, `Restructuring,
    other` 6.0): the second is not the first's amount rewritten. The first keeps AB-1 (22.0, its
    FY2025 20.0 from the bridge), the second is its own unclassified row (6.0), and with an
    unclassified add-back the FY2024 Adj. EBITDA needs the split."""
    rows = (
        ("AB-1", "Restructuring costs", "22.0"),
        ("AB-1", "Restructuring, other", "6.0"),
        ("AB-3", "Pro forma acquisition EBITDA", "4.0"),
    )
    run = Built("interim_adjusted", tmp_path, add_before_forecast(t417_for_fy24(rows)))
    income = "Income statement"
    figure(run.cell(income, "Restructuring costs", "FY2024"), snap.COPIED, "22.0")
    figure(run.cell(income, "Restructuring costs", "FY2025"), snap.COPIED, "20.0")
    figure(run.cell(income, "Restructuring, other (unclassified)", "FY2024"), snap.COPIED, "6.0")
    figure(run.cell(income, "Pro forma acquisition EBITDA", "FY2024"), snap.COPIED, "4.0")
    gap(run.cell(income, "Adj. EBITDA", "FY2024"), tr.NEEDS_SPLIT)


def test_a_metric_stated_twice_for_one_period_keeps_the_reason_stated_twice(tmp_path):
    """Round 3 (ride-along). `FFO / debt` written twice for FY2025 with 0.19 and 0.21 (the
    second under another case, `FFO / Debt`): As reported draws a gap whose reason is `stated
    twice`, not one of the figures."""
    run = Built("interim_adjusted", tmp_path)
    extra = [
        snap.SnapshotCell("Model", "Financials", "FFO / debt", "FY2025", snap.COPIED, "0.19",
                          "CP-1", "T4.9 Calculation register", 1),
        snap.SnapshotCell("Model", "Source financials", "FFO / Debt", "FY2025", snap.COPIED,
                          "0.21", "CP-1", "T4.9 Calculation register", 2),
    ]  # fmt: skip
    block = run.found[("Model", "Financials")]
    found = {**run.found, ("Model", "Financials"): replace(block, cells=(*block.cells, *extra))}
    cells = {(b.name, c.row, c.column): c for b in run.project(found) for c in b.cells}
    gap(cells["As reported", "FFO / debt", "FY2025"], tr.STATED_TWICE)


def test_an_unreadable_adjustments_table_draws_its_gap_line_on_the_model(tmp_path):
    """Round 3 (ride-along). A T4.17 table whose rows have no id cell is refused by the reader;
    the Model keeps its one-sentence line (row `Gap`, column `Text`, `The EBITDA adjustments
    table could not be read.`) instead of saying nothing."""
    rows = (("", "Restructuring costs", "22.0"), ("", "Run-rate synergies", "6.0"))
    run = Built("interim_adjusted", tmp_path, add_before_forecast(t417_for_fy24(rows)))
    lines = [
        c for b in run.blocks for c in b.cells if c.row == "Gap" and "EBITDA adjustments" in c.text
    ]
    assert [(c.kind, c.column, c.text) for c in lines] == [
        (GAP, "Text", "The EBITDA adjustments table could not be read.")
    ]


# --- RC21b, RC21c: where a written register ratio is placed ---------------------------------------


def t49_table(*rows):
    return T49_HEAD + "".join(t49_row(r) for r in rows) + "\n"


def test_a_register_ratio_for_a_part_year_column_stays_off_the_fixed_row(tmp_path):
    """RC21b. `Total debt / EBITDA` for `9M 2025` (6.32 = 1,440.0 / 228.0, nine months of EBITDA)
    and `Q4 2025` (18.13 = 1,450.0 / 80.0): quarterly and YTD columns keep the trailing figure
    (CS-R5): Total leverage 9M 2025 = 1,440.0 / (76.0 + 74.0 + 76.0 + 78.0 = 304.0) = 4.736842,
    Q4 2025 = 1,450.0 / (74.0 + 76.0 + 78.0 + 80.0 = 308.0) = 4.707792. The register cells go to
    As reported."""
    table = t49_table(
        ("Total debt / EBITDA", "Debt / reported EBITDA", "1440.0", "228.0", "9M 2025", "6.32", OK),
        ("Total debt / EBITDA", "Debt / reported EBITDA", "1450.0", "80.0", "Q4 2025", "18.13", OK),
    )
    run = Built("interim", tmp_path, add_before_forecast(table))
    computed(run.cell("Credit metrics", "Total leverage", "9M 2025"), "4.736842")
    computed(run.cell("Credit metrics", "Total leverage", "Q4 2025"), "4.707792")
    figure(run.cell("As reported", "Total debt / EBITDA", "9M 2025"), snap.COPIED, "6.32")
    figure(run.cell("As reported", "Total debt / EBITDA", "Q4 2025"), snap.COPIED, "18.13")


def test_a_register_figure_written_as_text_is_kept_as_reported_as_written(tmp_path):
    """RC21c. `4.63x` (a suffix) is not a figure the fixed row can carry: Total leverage FY2025
    stays computed, 1,450.0 / 308.0 = 4.707792, and the register cell is drawn under As reported
    as written. The stated gap `Not calculable: ...` for FY2024 `EBITDA / cash interest` is also
    under As reported (Interest cover FY2024 stays 292.0 / 62.0 = 4.709677)."""
    table = t49_table(
        ("Total debt / EBITDA", "Debt / reported EBITDA", "1450.0", "308.0", "FY2025", "4.63x", OK),
        ("EBITDA / cash interest", "Reported EBITDA / interest", "292.0", "–", "FY2024",
         "Not calculable: no FY2024 cash interest", "Not Calculable"),
    )  # fmt: skip
    run = Built("interim", tmp_path, add_before_forecast(table))
    computed(run.cell("Credit metrics", "Total leverage", "FY2025"), "4.707792")
    computed(run.cell("Credit metrics", "Interest cover", "FY2024"), "4.709677")
    figure(run.cell("As reported", "Total debt / EBITDA", "FY2025"), snap.COPIED, "4.63x")
    stated_gap = run.cell("As reported", "EBITDA / cash interest", "FY2024")
    assert stated_gap.kind == GAP and "Not calculable" in f"{stated_gap.text} {stated_gap.written}"


# --- RC28b: a YTD column with no printed date -----------------------------------------------------


def saturdays_without_ytd_dates(text):
    """The Period dates table with every quarter and fiscal-year end moved to the Saturday on or
    before it (52/53-week quarters) and the two `9M` rows not printed."""
    from datetime import date, timedelta

    out = []
    for line in text.splitlines():
        m = re.fullmatch(
            r"\| (Q[1-4] 20[0-9]{2}|9M 20[0-9]{2}|FY20[0-9]{2}) \| (\S+) \| (\S+) \|", line
        )
        if m and m[1].startswith("9M"):
            continue
        if m:
            end = date.fromisoformat(m[3])
            line = f"| {m[1]} | {m[2]} | {end - timedelta(days=(end.weekday() - 5) % 7)} |"
        out.append(line)
    return "\n".join(out) + "\n"


def test_a_ytd_column_without_a_printed_date_ends_with_its_last_quarter(tmp_path):
    """RC28b. Quarters and fiscal years are printed with Saturday ends (2024-03-30, 06-29, 09-28,
    12-28, 2025-03-29, 06-28, 09-27, 12-27) and the `9M` rows are not. `9M 2025` ends where Q3 2025
    ends, so its window is Q4 2024 to Q3 2025: LTM Structuring EBITDA = 76.0 + 74.0 + 76.0 + 78.0 =
    304.0 (the other columns: Q4 2024 292.0, Q1 2025 296.0, Q2 2025 300.0, Q3 2025 304.0, Q4 2025
    308.0). `9M 2024` has only three quarters behind it: `a quarter of the four is missing`."""
    run = Built("interim", tmp_path, saturdays_without_ytd_dates)
    for column, value in (
        ("Q4 2024", "292.0"), ("Q1 2025", "296.0"), ("Q2 2025", "300.0"),
        ("Q3 2025", "304.0"), ("Q4 2025", "308.0"), ("9M 2025", "304.0"),
    ):  # fmt: skip
        computed(run.cell("Credit metrics", "LTM Structuring EBITDA", column), value)
    gap(run.cell("Credit metrics", "LTM Structuring EBITDA", "9M 2024"), tr.QUARTER_MISSING)


# --- RC31: the Period dates cells ----------------------------------------------------------------


def test_the_period_dates_cells_are_copied_with_their_section_and_line(tmp_path):
    """RC31. Each cell of the `Period dates` block is a copy of the CP-1 Period table's end date
    (kind copied, module CP-1, section `Period dates`), carrying that row's line in the handoff."""
    run = Built("interim", tmp_path)
    lines = cs.MODEL_CASES["interim"].handoffs["CP-1"].read_text("utf-8").splitlines()
    at = {
        m[1]: (n, m[2])
        for n, ln in enumerate(lines, 1)
        if (
            m := re.fullmatch(
                r"\| (Q[1-4] 20[0-9]{2}|9M 20[0-9]{2}|FY20[0-9]{2}) \| \S+ \| (\S+) \|", ln
            )
        )
    }
    cells = [c for c in run.found[("Model", "Period dates")].cells if c.row in at]
    assert len(cells) == len(at) == 13
    for cell in cells:
        line, end = at[cell.row]
        assert (cell.kind, cell.module, cell.section) == (snap.COPIED, "CP-1", "Period dates")
        assert (cell.text, cell.line) == (end, line), cell.row
