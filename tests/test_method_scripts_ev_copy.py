"""CP-3's copy of CP-1C's T4.10 multiple: units, periods, short combined cells, none-rows.

SYNTHETIC: every handoff is hand-made; every expected value is worked by hand in the comment beside
it. Reuses the layouts of tests/test_method_scripts.py.
"""

import pytest

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts import FROM_T410, copies, cp3, edited, t410

BASIS_NO_METHOD = "CP-1C T4.10: minimum, median, maximum peer multiple x FY2024 EBITDA"
AGREED = [2.0, 4.2, 7.0]


def sent_copies(handoff, rows=None):
    return copies(ms.run("CP-3", cp3(FROM_T410 if rows is None else rows), {"CP-1C": handoff}))


def with_metric(handoff, metric):
    return handoff.replace("EBITDA 100", metric)


def mis_copied_base():
    return edited(
        "EV multiple", rows=edited("Enterprise value", rows=FROM_T410, base="450"), base="4.5x"
    )


# --- E-4: a period's digits are not the borrower metric's figures ---------------------------------


def test_a_period_in_the_borrower_metric_is_not_a_second_figure():
    # `FY2024 EBITDA 100`: 200/100 = 2.0, 420/100 = 4.2, 700/100 = 7.0.
    out = sent_copies(with_metric(t410(), "FY2024 EBITDA 100"))
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


def test_a_dated_ltm_borrower_metric_with_thousands_is_read():
    # `LTM Dec-2025 EBITDA 1,250`: 2,500/1,250 = 2.0, 5,250/1,250 = 4.2, 8,750/1,250 = 7.0.
    sent = with_metric(t410(low="2,500", median="5,250", high="8,750"), "LTM Dec-2025 EBITDA 1,250")
    out = sent_copies(sent)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


def test_a_borrower_metric_with_two_figures_stays_not_checked():
    out = sent_copies(with_metric(t410(), "EBITDA 100; adjusted 120"))
    assert {o.status for o in out} == {"not checked"}


# --- E-1: the scale and currency of each side ----------------------------------------

UNITLESS = {"low": "USD 200m", "median": "USD 420m", "high": "USD 700m", "unit": ""}


def test_a_metric_in_billions_is_converted_to_the_evs_millions():
    # EV USD 420m, metric USD 0.100bn = 100m: 200/100, 420/100, 700/100.
    out = sent_copies(with_metric(t410(**UNITLESS), "EBITDA USD 0.100bn"))
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


def test_a_mis_copied_base_is_disagreed_when_the_metric_is_in_billions():
    sent = with_metric(t410(**UNITLESS), "EBITDA USD 0.100bn")
    base = sent_copies(sent, mis_copied_base())[1]
    assert (base.status, base.recomputed) == ("disagreed", pytest.approx(4.2))


def test_a_metric_in_billions_to_one_place_agrees_on_base():
    # USD 0.1bn = 100m; 420/100 = 4.2.
    out = sent_copies(with_metric(t410(**UNITLESS), "EBITDA USD 0.1bn"))
    assert (out[1].status, out[1].recomputed) == ("agreed", pytest.approx(4.2))


def test_a_metric_in_another_currency_is_not_checked():
    out = sent_copies(with_metric(t410(**UNITLESS), "EBITDA EUR 100m"))
    assert {o.status for o in out} == {"not checked"}


def test_an_unstated_scale_on_one_side_is_read_as_before():
    # EV cells state `m`, the metric states none: 420/100 = 4.2 as before the scale was read.
    out = sent_copies(t410(**UNITLESS))
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


# --- E-2: a short combined cell is not read as every case's figure --------------------------------


def test_a_short_combined_cell_is_not_used_for_every_case():
    combined = """### T4.10 — Implied EV
| Method | Multiple Source/Value | Borrower Metric | Implied EV/Low/Median/High | Status |
|---|---|---|---|---|
| EV/EBITDA | T4.8, 4.2x | EBITDA 100 | 420 | Calculated |
"""
    rows = FROM_T410
    out = sent_copies(combined, rows)
    assert [o.status for o in out] == ["not checked"] * 3
    assert all("states no Low, Median and High" in o.reason for o in out)
    assert ms.issues("CP-3", cp3(rows), {"CP-1C": combined}) == ()


def test_a_method_less_basis_skips_a_combined_row_that_says_none():
    combined = """### T4.10 — Implied EV
| Method | Multiple Source/Value | Borrower Metric | Implied EV/Low/Median/High | Status |
|---|---|---|---|---|
| Peer EV/Revenue | T4.8 | Revenue 900 | Not Calculable | Not Calculable |
| Peer EV/EBITDA | T4.8, 4.2x | EBITDA 100 | 420 / 200 / 420 / 700 | Calculated |
"""
    rows = edited("EV basis", low=BASIS_NO_METHOD, base=BASIS_NO_METHOD, high=BASIS_NO_METHOD)
    assert [o.status for o in sent_copies(combined, rows)] == ["agreed"] * 3


# --- E-3: `Not calculable: <reason>` is no figure ----------------------------------------


def only_ebitda_and_not_calculable(sent_none):
    return t410().replace(
        "Not Calculable | Not Calculable | Not Calculable | Not Calculable: N=2",
        f"{sent_none} | {sent_none} | {sent_none} | {sent_none}",
    )


def test_a_not_calculable_row_with_a_reason_is_not_counted_as_a_row_with_a_figure():
    rows = edited("EV basis", low=BASIS_NO_METHOD, base=BASIS_NO_METHOD, high=BASIS_NO_METHOD)
    sent = only_ebitda_and_not_calculable("Not calculable: N=2")
    out = sent_copies(sent, rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


def test_a_mis_copied_base_is_disagreed_beside_a_not_calculable_reason_row():
    rows = mis_copied_base()
    basis = {"low": BASIS_NO_METHOD, "base": BASIS_NO_METHOD, "high": BASIS_NO_METHOD}
    rows = edited("EV basis", rows=rows, **basis)
    base = sent_copies(only_ebitda_and_not_calculable("Not calculable: N=2"), rows)[1]
    assert (base.status, base.recomputed) == ("disagreed", pytest.approx(4.2))


def test_a_bare_not_calculable_row_stays_skipped():
    rows = edited("EV basis", low=BASIS_NO_METHOD, base=BASIS_NO_METHOD, high=BASIS_NO_METHOD)
    assert [o.status for o in sent_copies(t410(), rows)] == ["agreed"] * 3


# --- audit F1, F2, F7: words and bare amounts in the borrower metric --------------------------


@pytest.mark.parametrize(
    "metric",
    [
        "Segment EBITDA 100 (three units)",
        "EBITDA 100 per unit basis",
        "EBITDA 100 - peak",
        "EBITDA 100 (k-adjusted)",
        "EBITDA 100 (per thousand subscribers basis)",
        "EBITDA 100 (ALL segments)",
    ],
)
def test_description_words_in_the_metric_are_not_a_scale_or_currency(metric):
    out = sent_copies(with_metric(t410(), metric))
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


@pytest.mark.parametrize("header", ["Borrower Metric", "Borrower Metric (USD bn)"])
def test_a_description_in_a_billions_ev_table_is_not_a_scale(header):
    # EV USD bn 0.2 / 0.42 / 0.7 over EBITDA 0.1 (USD bn): 2.0, 4.2, 7.0.
    sent = t410(low="0.2", median="0.42", high="0.7", unit=" (USD bn)")
    sent = with_metric(sent, "EBITDA 0.1 (pro forma for M&A)")
    out = sent_copies(sent.replace("Borrower Metric", header))
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


@pytest.mark.parametrize("metric", ["EBITDA 0.1bn", "EBITDA USD 0.1 bn", "EBITDA USD 100 mn"])
def test_a_scale_attached_to_the_metrics_figure_is_read(metric):
    # EV USD 420m (bn metric: 0.1bn = 100m) and 200/420/700 over 100m.
    sent = with_metric(t410(**UNITLESS), metric)
    out = sent_copies(sent)
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


def test_a_bare_amount_that_looks_like_a_year_is_a_figure():
    # EBITDA 2024: 4048 / 2024 = 2.0, 8501 / 2024 = 4.2, 14168 / 2024 = 7.0.
    out = sent_copies(with_metric(t410("4048", "8501", "14168"), "EBITDA 2024"))
    assert [o.status for o in out] == ["agreed"] * 3
    # EBITDA USD 2000m: 4000 / 2000 = 2.0, 8400 / 2000 = 4.2, 14000 / 2000 = 7.0.
    out = sent_copies(with_metric(t410("4000", "8400", "14000"), "EBITDA USD 2000m"))
    assert [o.status for o in out] == ["agreed"] * 3


def test_a_second_amount_after_a_year_like_figure_is_not_one_figure():
    sent = with_metric(t410("4000", "8400", "14000"), "EBITDA USD 2000m incl. 150m synergies")
    assert {o.status for o in sent_copies(sent)} == {"not checked"}


@pytest.mark.parametrize(
    "metric",
    ["EBITDA 100 (2024E)", "EBITDA 100 / FY2024", "EBITDA 100 (31/12/2024)", "May 2024 EBITDA 100"],
)
def test_a_marked_period_is_still_set_aside(metric):
    out = sent_copies(with_metric(t410(), metric))
    assert [o.status for o in out] == ["agreed"] * 3


# --- C12F-2: a bare year beside one currency figure is a period (CP-1C T4.10) ---------------------


@pytest.mark.parametrize(
    "metric", ["EBITDA 2024 USD 500m", "EBITDA USD 500m (2024)", "2024 EBITDA USD 500m"]
)
def test_cp1c_a_bare_year_beside_one_currency_figure_is_a_period(metric):
    from tests.test_method_scripts_rest import cp1c, cp1c_by

    text = cp1c().replace("EBITDA FY2024 USD 500m", metric)
    assert text != cp1c()
    found = cp1c_by(text)
    for case in ("Low", "Base", "High"):
        assert found[f"Implied EV {case}: EV/EBITDA trading comps"].status == "agreed", case


# --- Task 3.2: semicolon-labelled T4.10 cells & Dual-EV selection -------------------------------


def _dual_t410(
    *,
    t48_vals: tuple[str, str, str] | None = ("200", "420", "700"),
    t49_vals: tuple[str, str, str] | None = ("300", "600", "800"),
    t48_method: str = "Public Trading EV/EBITDA (T4.8)",
    t49_method: str = "Precedent M&A TV/EBITDA (T4.9)",
) -> str:
    rows: list[str] = []
    if t48_vals is not None:
        rows.append(
            f"| {t48_method} | T4.6 | EBITDA 100 | {t48_vals[0]} | {t48_vals[1]} | {t48_vals[2]} |"
        )
    if t49_vals is not None:
        rows.append(
            f"| {t49_method} | T4.6 | EBITDA 100 | {t49_vals[0]} | {t49_vals[1]} | {t49_vals[2]} |"
        )
    return "\n".join(
        [
            "## Findings",
            "### T4.10 — Implied EV",
            (
                "| Method | Multiple Source/Value | Borrower Metric | Low (USD m) "
                "| Median (USD m) | High (USD m) |"
            ),
            "|---|---|---|---|---|---|",
            *rows,
        ]
    )


def test_semicolon_labelled_combined_t410_cell_is_parsed_for_all_cases():
    # Live gpt-6.1-sol T4.10 format:
    # Low 1,140/150 = 7.6x; Median 1,425/150 = 9.5x; High 1,567.50/150 = 10.45x.
    cell = "Low USD 1,140.00 million; median USD 1,425.00 million; high USD 1,567.50 million"
    combined = (
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric | Implied EV/Low/Median/High "
        "| Status |\n"
        "|---|---|---|---|---|\n"
        f"| Public Trading EV/EBITDA | T4.8 | EBITDA USD 150.00 million | {cell} | Calculated |\n"
    )
    rows = edited("Enterprise value", low="1,140", base="1,425", high="1,567.5")
    rows = edited("EV multiple", rows=rows, low="7.6x", base="9.5x", high="10.45x")
    rows = edited("EV metric", rows=rows, low="150", base="150", high="150")
    rows = edited(
        "EV basis",
        rows=rows,
        low="CP-1C T4.10 EV/EBITDA (Public Trading)",
        base="CP-1C T4.10 EV/EBITDA (Public Trading)",
        high="CP-1C T4.10 EV/EBITDA (Public Trading)",
    )
    out = sent_copies(combined, rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx([7.6, 9.5, 10.45])


def test_incomplete_labelled_combined_cell_stays_not_checked():
    cell = "Low USD 1,140.00 million; high USD 1,567.50 million"
    combined = (
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric | Implied EV/Low/Median/High "
        "| Status |\n"
        "|---|---|---|---|---|\n"
        f"| Public Trading EV/EBITDA | T4.8 | EBITDA USD 150.00 million | {cell} | Calculated |\n"
    )
    out = sent_copies(combined, FROM_T410)
    assert [o.status for o in out] == ["not checked"] * 3
    assert all("states no Low, Median and High" in o.reason for o in out)


@pytest.mark.parametrize(
    "basis",
    [
        "CP-1C T4.10 EV/EBITDA",
        "CP-1C T4.10 T4.8 EV/EBITDA",
        "CP-1C T4.10 EV/EBITDA (Public Trading)",
        "CP-1C T4.10 EV/EBITDA — T4.8",
        "CP-1C T4.10",
    ],
)
def test_dual_ev_t410_selects_t48_without_collision(basis):
    # T4.8: 2.0x / 4.2x / 7.0x; T4.9: 3.0x / 6.0x / 8.0x.
    rows = edited("EV basis", low=basis, base=basis, high=basis)
    out = sent_copies(_dual_t410(), rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx([2.0, 4.2, 7.0])


@pytest.mark.parametrize(
    "basis",
    [
        "CP-1C T4.10 T4.9 TV/EBITDA",
        "CP-1C T4.10 Precedent M&A EV/EBITDA",
        "CP-1C T4.10 T4.9 EV/EBITDA",
        "CP-1C T4.10 TV/EBITDA",
    ],
)
def test_dual_ev_t410_explicit_t49_anchor_selects_t49(basis):
    # T4.9: 300/100=3.0x, 600/100=6.0x, 800/100=8.0x.
    rows = edited("Enterprise value", low="300", base="600", high="800")
    rows = edited("EV multiple", rows=rows, low="3.0x", base="6.0x", high="8.0x")
    rows = edited("EV basis", rows=rows, low=basis, base=basis, high=basis)
    out = sent_copies(_dual_t410(), rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx([3.0, 6.0, 8.0])


@pytest.mark.parametrize(
    ("t48_vals", "basis"),
    [
        (None, "CP-1C T4.10 T4.9 TV/EBITDA"),
        (None, "CP-1C T4.10 EV/EBITDA"),
        (("Not Calculable", "Not Calculable", "Not Calculable"), "CP-1C T4.10 EV/EBITDA"),
        (("Not Calculable", "Not Calculable", "Not Calculable"), "CP-1C T4.10 T4.9 TV/EBITDA"),
    ],
)
def test_private_issuer_t49_only_or_t48_not_calculable_falls_back_to_t49(t48_vals, basis):
    rows = edited("Enterprise value", low="300", base="600", high="800")
    rows = edited("EV multiple", rows=rows, low="3.0x", base="6.0x", high="8.0x")
    rows = edited("EV basis", rows=rows, low=basis, base=basis, high=basis)
    out = sent_copies(_dual_t410(t48_vals=t48_vals), rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx([3.0, 6.0, 8.0])


def test_ev_rev_and_tv_rev_aliases_match_revenue_rows():
    t410_rev = (
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric | Low (USD m) "
        "| Median (USD m) | High (USD m) |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/Revenue (T4.8) | T4.6 | Revenue 500 | 1,000 | 2,100 | 3,500 |\n"
        "| Precedent M&A TV/Rev (T4.9) | T4.6 | Revenue 500 | 1,500 | 3,000 | 4,000 |\n"
    )
    # T4.8: 1000/500=2.0x, 2100/500=4.2x, 3500/500=7.0x via EV/Rev.
    b_tr = "CP-1C T4.10 EV/Rev"
    rows_tr = edited("EV basis", low=b_tr, base=b_tr, high=b_tr)
    out_tr = sent_copies(t410_rev, rows_tr)
    assert [o.status for o in out_tr] == ["agreed"] * 3
    assert [o.recomputed for o in out_tr] == pytest.approx([2.0, 4.2, 7.0])

    # T4.9: 1500/500=3.0x, 3000/500=6.0x, 4000/500=8.0x via Precedent M&A EV/Revenue.
    rows_tx = edited("Enterprise value", low="1,500", base="3,000", high="4,000")
    rows_tx = edited("EV multiple", rows=rows_tx, low="3.0x", base="6.0x", high="8.0x")
    rows_tx = edited(
        "EV basis",
        rows=rows_tx,
        low="CP-1C T4.10 Precedent M&A EV/Revenue",
        base="CP-1C T4.10 Precedent M&A EV/Revenue",
        high="CP-1C T4.10 Precedent M&A EV/Revenue",
    )
    out_tx = sent_copies(t410_rev, rows_tx)
    assert [o.status for o in out_tx] == ["agreed"] * 3
    assert [o.recomputed for o in out_tx] == pytest.approx([3.0, 6.0, 8.0])


@pytest.mark.parametrize(
    ("basis", "expected"),
    [
        ("CP-1C T4.10; T4.9 TV/EBITDA", [3.0, 6.0, 8.0]),
        ("CP-1C T4.10 (Base) T4.9 TV/EBITDA", [3.0, 6.0, 8.0]),
        ("CP-1C T4.10 EV/EBITDA; T4.9 Precedent M&A", [3.0, 6.0, 8.0]),
        ("CP-1C T4.10 EV/EBITDA (Peer Median, T4.9)", [3.0, 6.0, 8.0]),
        ("CP-1C T4.10 Trading Comps EV/EBITDA", [2.0, 4.2, 7.0]),
    ],
)
def test_copy_basis_variants_preserve_source_and_method(basis, expected):
    if expected[1] == 6.0:
        rows = edited("Enterprise value", low="300", base="600", high="800")
        rows = edited("EV multiple", rows=rows, low="3.0x", base="6.0x", high="8.0x")
    else:
        rows = FROM_T410
    rows = edited("EV basis", rows=rows, low=basis, base=basis, high=basis)
    out = sent_copies(_dual_t410(), rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(expected)


def test_trading_comps_basis_preserves_ev_ebitda_on_four_row_t410():
    four_row = (
        "## Findings\n"
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric | Low (USD m) "
        "| Median (USD m) | High (USD m) |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA 100 | 200 | 420 | 700 |\n"
        "| Public Trading EV/Revenue (T4.8) | T4.6 | Revenue 500 | 1,000 | 2,100 | 3,500 |\n"
        "| Precedent M&A TV/EBITDA (T4.9) | T4.6 | EBITDA 100 | 300 | 600 | 800 |\n"
        "| Precedent M&A TV/Rev (T4.9) | T4.6 | Revenue 500 | 1,500 | 3,000 | 4,000 |\n"
    )
    basis = "CP-1C T4.10 Trading Comps EV/EBITDA"
    rows = edited("EV basis", low=basis, base=basis, high=basis)
    out = sent_copies(four_row, rows)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


@pytest.mark.parametrize(
    "cell",
    [
        "Implied EV: Low USD 200m; Median USD 420m; High USD 700m",
        "EV: Low USD 200m; Median USD 420m; High USD 700m",
    ],
)
def test_labelled_combined_cell_strips_ev_prefix(cell):
    combined = (
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric | Implied EV/Low/Median/High |\n"
        "|---|---|---|---|\n"
        f"| Public Trading EV/EBITDA | T4.8 | EBITDA 100 | {cell} |\n"
    )
    out = sent_copies(combined, FROM_T410)
    assert [o.status for o in out] == ["agreed"] * 3
    assert [o.recomputed for o in out] == pytest.approx(AGREED)


def test_labelled_combined_cell_does_not_split_slashes_inside_parentheses():
    from deploy_workflow import method_scripts_cp3_ev as cp3_ev

    parsed = cp3_ev._parse_labelled_cell("Low: 200 (EV/EBITDA); Median: 420; High: 700")
    assert parsed == {"Low": "200 (EV/EBITDA)", "Base": "420", "High": "700"}
