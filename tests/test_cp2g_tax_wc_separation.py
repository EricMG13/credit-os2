"""D1620: CP-2G is told to give cash tax and working capital as separate drivers, and the launcher
sends an answer back that does not, where its instructions carry the contract pin. Synthetic
figures; every expected figure is worked by hand here."""

import json
import types
from typing import Any

import pytest
from test_cpos_launch import all_instructions

from deploy_workflow.owners import cpos_forecast, cpos_launch, cpos_launch_forecast_check
from deploy_workflow.owners.cpos_launch_prompts import (
    FORECAST_BLOCK,
    LAYER1_FORECAST_BLOCK,
    TAX_WC_SEPARATION_RULE,
)
from tests.test_cpos_forecast_review import _block, _cp1, _forecast_text

NAMES = ("cash_tax_pct_revenue", "working_capital_pct_revenue")
REASON = "Cash tax and working capital not separated: "
SYNTHETIC = "Synthetic; not analytical review."
# Revenue 1000 grows 5% a year: 1050, 1102.5, 1157.625. Cash tax is 4% and working capital 6%
# of it (together the combined 10%): 42, 44.1, 46.305 and 63, 66.15, 69.4575.
TAX_LINES = ("42", "44.1", "46.305")
WC_LINES = ("63", "66.15", "69.4575")
YEARS = (2026, 2027, 2028)


def _driver(*values: str) -> dict[str, Any]:
    return {
        "values": list(values),
        "category": "Analyst Interpretation",
        "rationale": "Synthetic.",
        "limitation": None,
    }


def _lines(tax: str | None, wc: str | None) -> dict[str, Any]:
    def line(amount: str | None) -> dict[str, Any]:
        if amount is None:
            return {"amount": None, "reason": "Not forecast in this synthetic case."}
        return {"amount": amount, "basis": "Synthetic driver times revenue."}

    out: dict[str, Any] = {
        metric: {"amount": None, "reason": "Not forecast in this synthetic case."}
        for metric in cpos_forecast.FORECAST_METRICS
    }
    return out | {"tax": line(tax), "working_capital": line(wc)}


def _answer(
    *,
    split: tuple[str, str] | None = ("0.04", "0.06"),
    scope: tuple[str, ...] = (SYNTHETIC,),
    case: dict[str, Any] | None = None,
    null_line: str | None = None,
    revenue: str | None = "1000",
    both_operands: bool = True,
) -> dict[str, Any]:
    """A pinned CP-2G answer: base drivers split 4% and 6% (or combined only), lines written."""
    document = json.loads(_block("FY2025", 2026).split("```json\n")[1].split("\n```")[0])
    document.update(currency="USD", scale=1, scope_limits=list(scope))
    if split is not None:
        drivers = document["base_drivers"]
        drivers["cash_tax_pct_revenue"] = _driver(*[split[0]] * 3)
        drivers["working_capital_pct_revenue"] = _driver(*[split[1]] * 3)
    if case is not None:
        document["upside_drivers"] = case
    if revenue is None:
        document["base"]["revenue"] = {"amount": None, "reason": "CP-1 states none."}
    else:
        document["base"]["revenue"]["amount"] = revenue
    if not both_operands:
        document["base"]["wc"] = {"amount": None, "reason": "CP-1 states none."}
    cases = ["REFERENCE", "DOWNSIDE"] + (["UPSIDE"] if case is not None else [])
    document["forecast_lines"] = [
        {
            "case": name,
            "year": year,
            "lines": _lines(
                None if (null_line == "tax" and i == 0) or revenue is None else TAX_LINES[i],
                None if (null_line == "wc" and i == 0) or revenue is None else WC_LINES[i],
            ),
            "business_units": {},
            "business_units_reason": "Only consolidated revenue was forecast.",
        }
        for name in cases
        for i, year in enumerate(YEARS)
    ]
    return document


def _issues(
    document: dict[str, Any], *, pinned: bool = True, cp1: str | None = None
) -> list[str]:
    """The issues about the two drivers (each names both), for a task whose CP-1 prints the
    synthetic base operands."""
    task = types.SimpleNamespace(
        module_id="CP-2G",
        handoffs={"CP-1": (cp1 or _cp1("FY2025", "twelve")).encode()},
        prior_issues=None,
    )
    found = cpos_launch._forecast_issues(
        task, _forecast_text(document), require_lines=True, require_tax_wc=pinned
    )
    return [issue for issue in found if all(name in issue for name in NAMES)]


# --- the instruction -----------------------------------------------------------------------------


def test_a_prepared_cp2g_instruction_holds_the_pin_and_the_rule_before_the_method(tmp_path):
    _, texts = all_instructions(tmp_path)
    pin = f"\n\n{cpos_launch_forecast_check.CP2G_TAX_WC_CONTRACT}."
    head, mark, method = texts["CP-2G"].partition(cpos_launch.METHOD_MARK)
    assert mark and pin in head
    assert TAX_WC_SEPARATION_RULE in head
    for name in NAMES:
        assert f"`{name}`" in head
        assert name not in method
        assert name not in texts["CP-1"]
    assert pin not in texts["CP-1"]
    assert FORECAST_BLOCK.count(pin) == 1 and pin not in LAYER1_FORECAST_BLOCK


# --- the check, pinned ---------------------------------------------------------------------------


def test_a_complete_split_raises_nothing():
    assert _issues(_answer()) == []


@pytest.mark.parametrize("extra", [(), (REASON,), (REASON + "  ",)])
def test_combined_only_with_no_reason_is_sent_back_naming_both_drivers(extra):
    (issue,) = _issues(_answer(split=None, scope=(SYNTHETIC, *extra), both_operands=False))
    assert REASON in issue and "scope_limits" in issue


def test_combined_only_with_a_reason_is_accepted_when_an_operand_is_missing():
    scope = (SYNTHETIC, REASON + "CP-1 prints no working-capital movement.")
    assert _issues(_answer(split=None, scope=scope, both_operands=False)) == []


def test_combined_only_with_a_reason_is_refused_when_both_operands_have_amounts():
    scope = (SYNTHETIC, REASON + "The split is not material.")
    (issue,) = _issues(_answer(split=None, scope=scope))
    assert "both" in issue and "CP-1" in issue


@pytest.mark.parametrize("which", NAMES)
@pytest.mark.parametrize("with_reason", [False, True])
def test_a_lone_component_is_sent_back_whatever_scope_limits_says(which, with_reason):
    scope = (SYNTHETIC, REASON + "Why.") if with_reason else (SYNTHETIC,)
    document = _answer(split=None, scope=scope)
    document["base_drivers"][which] = _driver("0.10", "0.10", "0.10")
    (issue,) = _issues(document)
    assert "only" in issue


@pytest.mark.parametrize(
    "case",
    [
        {"cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05")},
        {"working_capital_pct_revenue": _driver("0.07", "0.07", "0.07")},
    ],
)
def test_a_case_that_gives_a_component_when_the_base_gives_neither_is_sent_back(case):
    scope = (SYNTHETIC, REASON + "CP-1 prints no working-capital movement.")
    (issue,) = _issues(_answer(split=None, scope=scope, both_operands=False, case=case))
    assert "upside_drivers" in issue


@pytest.mark.parametrize(
    "case",
    [
        {"cash_tax_pct_revenue": _driver("0.04", "0.04", "0.04")},
        {"tax_wc_pct_revenue": _driver("0.10", "0.10", "0.10")},
        {
            "cash_tax_pct_revenue": _driver("0.04", "0.04", "0.04"),
            "tax_wc_pct_revenue": _driver("0.10", "0.10", "0.10"),
        },
        {
            "cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05"),
            "working_capital_pct_revenue": _driver("0.05", "0.05", "0.05"),
        },
    ],
)
def test_a_case_that_gives_one_or_two_of_the_three_is_sent_back_even_when_it_adds_up(case):
    (issue,) = _issues(_answer(case=case))
    assert "upside_drivers" in issue


def test_a_case_that_gives_all_three_raises_nothing():
    case = {
        "cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05"),
        "working_capital_pct_revenue": _driver("0.06", "0.06", "0.06"),
        "tax_wc_pct_revenue": _driver("0.11", "0.11", "0.11"),
    }
    assert _issues(_answer(case=case)) == []


@pytest.mark.parametrize("line", ["tax", "wc"])
def test_a_null_written_line_with_both_drivers_and_revenue_is_sent_back(line):
    (issue,) = _issues(_answer(null_line=line))
    assert "forecast_lines" in issue


def test_null_lines_with_a_reason_are_right_when_base_revenue_is_missing():
    assert _issues(_answer(revenue=None)) == []


def test_zero_base_revenue_is_an_amount_so_zero_lines_are_accepted():
    document = _answer(revenue="0")
    for year in document["forecast_lines"]:
        year["lines"] |= _lines("0", "0")
    cp1 = _cp1("FY2025", "twelve").replace("| revenue | 1000 |", "| revenue | 0 |")
    assert _issues(document, cp1=cp1) == []


def test_a_declined_forecast_raises_nothing():
    document = _answer(split=None)
    for driver in document["base_drivers"].values():
        driver["values"] = [None, None, None]
    document.pop("forecast_lines")
    assert _issues(document) == []


def test_without_the_pin_a_combined_only_answer_is_judged_as_before():
    assert _issues(_answer(split=None), pinned=False) == []


# --- publication ---------------------------------------------------------------------------------


def test_separate_base_drivers_and_an_upside_changing_all_three_publish_separate_amounts():
    case = {
        "cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05"),
        "working_capital_pct_revenue": _driver("0.06", "0.06", "0.06"),
        "tax_wc_pct_revenue": _driver("0.11", "0.11", "0.11"),
    }
    files = cpos_forecast.model_files(
        _cp1("FY2025", "twelve").encode(), _forecast_text(_answer(case=case)).encode()
    )
    outputs = json.loads(files["forecast_exact.json"])["outputs"]
    first = outputs["REFERENCE"]["years"][0]
    # Revenue 1000 x 1.05 = 1050: 4% is 42, 6% is 63 and the combined 10% is 105.
    assert [first[k]["amount"] for k in ("cash_tax", "working_capital", "tax_wc")] == [
        "42",
        "63",
        "105",
    ]
    upside = outputs["UPSIDE"]["years"][0]
    # The same revenue: 5% is 52.5, 6% is 63 and the combined 11% is 115.5.
    assert [upside[k]["amount"] for k in ("cash_tax", "working_capital", "tax_wc")] == [
        "52.5",
        "63",
        "115.5",
    ]


def test_a_year_three_tax_of_fourteen_decimals_is_published_whole_and_written_at_twelve():
    # Revenue 100 grows 0.01% a year: year three is 100 x 1.0001^3 = 100.0300030001. A tax share
    # of 0.01% of it is 0.01000300030001; rounded at the twelfth decimal, 0.010003000300.
    cp1 = _cp1("FY2025", "twelve").replace("| revenue | 1000 |", "| revenue | 100 |")
    document = _answer(split=("0.0001", "0"), revenue="100")
    drivers = document["base_drivers"]
    drivers["revenue_growth"] = _driver("0.0001", "0.0001", "0.0001")
    drivers["tax_wc_pct_revenue"] = _driver("0.0001", "0.0001", "0.0001")
    for year in document["forecast_lines"]:
        year["lines"] |= _lines("0.010003000300", "0")
    files = cpos_forecast.model_files(cp1.encode(), _forecast_text(document).encode())
    third = json.loads(files["forecast_exact.json"])["outputs"]["REFERENCE"]["years"][2]
    assert third["cash_tax"]["amount"] == "0.01000300030001"
    assert _issues(document, cp1=cp1) == []
