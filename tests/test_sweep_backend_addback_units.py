"""BACKEND-Q-015: add-backs of another unit never sum into Adj. EBITDA (CS-R7: every operand is a
cell in the same unit). Expected values are the hand workings of
`test_credit_snapshot_model_review.test_a_perioded_bridge_register_gives_adj_ebitda_in_a_second_column`:
292.0 + 22.0 + 6.0 + 4.0 = 324.0 Structuring; Adjustments 22.0 + 4.0 = 26.0; Adj. EBITDA 318.0."""

from __future__ import annotations

import pytest
from test_credit_snapshot_model_review import T417, Built, add_before_forecast, computed, gap

IS = "Income statement"
UNITS = "the figures are in different units"


def _built(tmp_path, register_unit):
    table = T417.replace("| GBP | millions |", register_unit)
    return Built("interim_adjusted", tmp_path, add_before_forecast(table))


def test_register_in_another_currency_makes_adj_ebitda_a_units_gap(tmp_path):
    run = _built(tmp_path, "| USD | millions |")
    gap(run.cell(IS, "Adj. EBITDA", "FY2024"), UNITS)
    gap(run.cell(IS, "Adjustments", "FY2024"), UNITS)


@pytest.mark.parametrize("register_unit", ["| GBP | millions |", "| GBP | m |", "| GBP | mn |"])
def test_register_in_the_same_unit_still_computes(tmp_path, register_unit):
    run = _built(tmp_path, register_unit)
    computed(run.cell(IS, "Adjustments", "FY2024"), "26.0")
    computed(run.cell(IS, "Adj. EBITDA", "FY2024"), "318.0")


def _bridge_in(unit):
    def edit(text):
        head, sep, tail = text.partition("### Chart data: EBITDA bridge")
        body, sep2, rest = tail.partition("## Segment schedule")
        return head + sep + body.replace("GBP millions", unit) + sep2 + rest

    return edit


def test_chart_bridge_in_another_unit_makes_adj_ebitda_a_units_gap(tmp_path):
    run = Built("interim_adjusted", tmp_path, _bridge_in("USD millions"))
    gap(run.cell(IS, "Adj. EBITDA", "FY2025"), UNITS)


def test_chart_bridge_in_the_same_unit_still_computes(tmp_path):
    run = Built("interim_adjusted", tmp_path, _bridge_in("GBP m"))
    computed(run.cell(IS, "Adj. EBITDA", "FY2025"), "332.0")
