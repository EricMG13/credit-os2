"""D1620: CP-2G is told to give cash tax and working capital as separate drivers, and the launcher
sends an answer back that does not, where its instructions carry the contract pin. Synthetic
figures; every expected figure is worked by hand here."""

import copy
import json
import re
import types
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from test_cpos_launch import PROOF_HANDOFFS, all_instructions, answer, good_task
from test_qa_s6_rows import HEADING, _replace_once

from deploy_workflow.handoff_contract import _checked_handoff
from deploy_workflow.owners import cpos_forecast, cpos_launch, cpos_launch_forecast_check
from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_prompts import (
    FORECAST_BLOCK,
    LAYER1_FORECAST_BLOCK,
    TAX_WC_RULE,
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
# An upside with cash tax at 5% (the same revenue): 52.5, 55.125 and 57.88125; working capital stays
# at 6% of revenue, and the combined driver is 11%. The downside shock moves EBITDA and interest,
# not revenue, so its lines are the reference case's.
UPSIDE_TAX_LINES = ("52.5", "55.125", "57.88125")
YEARS = (2026, 2027, 2028)
# An upside giving cash tax 3% and working capital 7% (still the combined 10%) on the same revenue:
# 1050 x 0.03, 1102.5 x 0.03, 1157.625 x 0.03 and 1050 x 0.07, 1102.5 x 0.07, 1157.625 x 0.07.
SHIFT_TAX_LINES = ("31.5", "33.075", "34.72875")
SHIFT_WC_LINES = ("73.5", "77.175", "81.03375")
WHY = "CP-1 prints one combined figure."
SCOPE_WITH_REASON = (SYNTHETIC, REASON + WHY)
# The clauses of the correction text, each compared as a whole string.
APART = "If CP-1 prints the two separately"
NOT = "If it does not"
KEEP = f"keep no `scope_limits` line starting `{REASON}`"
LINE = f"start one `scope_limits` line with `{REASON}`"
NULLS = (
    "state `base.taxes`, `base.wc`, and `tax` and `working_capital` in `forecast_lines`, "
    "as null with a reason"
)
EMPTY = "a case left with no driver is null and its `UPSIDE` or `DOWNSIDE_DRIVERS` entries go"
# CP-1 printing one combined taxes-and-working-capital row of (30) and no working-capital row.
COMBINED_CP1 = (
    _cp1("FY2025", "twelve")
    .replace("| taxes | 20 |", "| taxes and wc | (30) |")
    .replace("| wc | (10) | USD millions | Synthetic. | 10-K |\n", "")
)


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
    revenue: str | None = "1000",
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
    cases = ["REFERENCE", "DOWNSIDE"] + (["UPSIDE"] if case is not None else [])
    tax_lines = {"REFERENCE": TAX_LINES, "DOWNSIDE": TAX_LINES, "UPSIDE": UPSIDE_TAX_LINES}
    document["forecast_lines"] = [
        {
            "case": name,
            "year": year,
            "lines": _lines(
                None if revenue is None else tax_lines[name][i],
                None if revenue is None else WC_LINES[i],
            ),
            "business_units": {},
            "business_units_reason": "Only consolidated revenue was forecast.",
        }
        for name in cases
        for i, year in enumerate(YEARS)
    ]
    return document


def _null_line(document: dict[str, Any], key: str) -> None:
    """The first written year states no amount for the line `key` (`tax` or `working_capital`)."""
    document["forecast_lines"][0]["lines"][key] = {"amount": None, "reason": "Not forecast."}


def _fill_line(document: dict[str, Any], key: str, case: str) -> None:
    """The case's first written year states an amount for the line `key`."""
    entry = next(e for e in document["forecast_lines"] if e["case"] == case)
    entry["lines"][key] = {"amount": "42", "basis": "Synthetic driver times revenue."}


def _without_wc_operand(document: dict[str, Any]) -> None:
    document["base"]["wc"] = {"amount": None, "reason": "CP-1 states none."}


def _null() -> dict[str, Any]:
    return {"amount": None, "reason": WHY}


def _combine(document: dict[str, Any]) -> dict[str, Any]:
    """Both operands name the one combined row of `COMBINED_CP1`."""
    for key in ("taxes", "wc"):
        document["base"][key].update(amount="30", row="taxes and wc", period="FY2025")
    return document


def _renamed(document: dict[str, Any]) -> dict[str, Any]:
    """Every stated base amount names a cell (its key as the row, `FY2025` as the period)."""
    document = copy.deepcopy(document)
    for key, operand in document["base"].items():
        if operand["amount"] is not None:
            operand.update(row=key, period="FY2025")
    return document


def _lone(document: dict[str, Any], key: str = "cash_tax_pct_revenue") -> dict[str, Any]:
    document["base_drivers"][key] = _driver("0.10", "0.10", "0.10")
    return document


def _unsupported(field: str | None, case: str, drivers: dict[str, Any] | None) -> dict[str, Any]:
    """CP-1 prints one combined figure: both operands missing, the reason line, every line null,
    and, where `field` is given, that case stating `drivers` with its own null lines."""
    document = _answer(split=None, scope=SCOPE_WITH_REASON)
    for key in ("taxes", "wc"):
        document["base"][key] = _null()
    for entry in document["forecast_lines"]:
        entry["lines"] = _lines(None, None)
    if field is not None:
        document[field] = drivers
        document["forecast_lines"] += [
            {**copy.deepcopy(entry), "case": case}
            for entry in document["forecast_lines"]
            if entry["case"] == "REFERENCE"
        ]
    return document


def _drop_case(document: dict[str, Any], field: str, case: str) -> None:
    """Take the component drivers out of the case; a case left with no driver is null and its
    `forecast_lines` entries go."""
    for key in NAMES:
        document[field].pop(key, None)
    if not document[field]:
        document[field] = None
        document["forecast_lines"] = [e for e in document["forecast_lines"] if e["case"] != case]


def _follow_none(document: dict[str, Any]) -> dict[str, Any]:
    """Follow the correction that gives no split, by editing the answer itself."""
    document = copy.deepcopy(document)
    for key in ("taxes", "wc"):
        document["base"][key] = _null()
    for key in NAMES:
        document["base_drivers"].pop(key, None)
    for field, case in (("upside_drivers", "UPSIDE"), ("downside_drivers", "DOWNSIDE_DRIVERS")):
        if document.get(field):
            _drop_case(document, field, case)
    for entry in document["forecast_lines"]:
        entry["lines"] |= {"tax": _null(), "working_capital": _null()}
    if not any(line.startswith(REASON) for line in document["scope_limits"]):
        document["scope_limits"].append(REASON + WHY)
    return document


def _follow_split(document: dict[str, Any]) -> dict[str, Any]:
    """Follow the correction that gives the split, by editing the answer itself."""
    document = copy.deepcopy(document)
    drivers = document["base_drivers"]
    drivers["cash_tax_pct_revenue"] = _driver("0.04", "0.04", "0.04")
    drivers["working_capital_pct_revenue"] = _driver("0.06", "0.06", "0.06")
    document["scope_limits"] = [s for s in document["scope_limits"] if not s.startswith(REASON)]
    for entry in document["forecast_lines"]:
        year = YEARS.index(entry["year"])
        entry["lines"] = _lines(TAX_LINES[year], WC_LINES[year])
    return document


def _only(document: dict[str, Any], cp1: str | None = None) -> str:
    """The one issue the launcher raises for the answer."""
    (issue,) = _all(document, cp1=cp1)
    return issue


def _has(issue: str, *present: str, absent: tuple[str, ...] = ()) -> None:
    assert not [text for text in present if text not in issue]
    assert not [text for text in absent if text in issue]


def _task(cp1: str | None = None) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        module_id="CP-2G",
        handoffs={"CP-1": (cp1 or _cp1("FY2025", "twelve")).encode()},
        prior_issues=None,
    )


def _split(
    document: dict[str, Any], cp1: str | None = None, *, lines: bool = True
) -> tuple[str, ...]:
    """What `tax_wc_issues` says of the parsed answer."""
    inputs = cpos_forecast.parse(
        _forecast_text(document), cp1 or _cp1("FY2025", "twelve"), require_lines=lines
    )
    return cpos_launch_forecast_check.tax_wc_issues(inputs)


def _all(
    document: dict[str, Any], *, pinned: bool = True, cp1: str | None = None
) -> tuple[str, ...]:
    """Every forecast issue of the answer, as the launcher raises them."""
    return cpos_launch._forecast_issues(
        _task(cp1), _forecast_text(document), require_lines=True, require_tax_wc=pinned
    )


# --- the instruction ---------------------------------------------------------------------------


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


def test_the_rounding_order_of_the_three_drivers_is_stated_as_governing():
    # TAX_WC_SEPARATION_RULE says to reconcile exactly before rounding; the new text rounds the two
    # first and writes their sum. The new text says which order applies to these three drivers.
    assert "For these three drivers this rounding order governs" in FORECAST_BLOCK


# --- through the launcher's checker, on a really prepared CP-2G instruction --------------------


@pytest.fixture
def accept(tmp_path: Path):
    """`accept(instructions, edit)` is the complete list of issues the launcher's checker gives the
    proof CP-2G reply (separate drivers) after `edit` changes its inputs block, and `instructions`
    is the prepared CP-2G instruction: pinned, unpinned, or with the pin only after the method."""
    prepared, task, context = good_task(tmp_path, "CP-2G", "distressed_restructuring")
    handoffs = {name: (PROOF_HANDOFFS / f"{name}.md").read_bytes() for name in ("CP-1", "CP-2A")}
    context["handoffs"] = {n: {"sha256": sha256(raw).hexdigest()} for n, raw in handoffs.items()}
    envelope = answer(context, list(prepared.layout.routes))
    findings = (PROOF_HANDOFFS / "CP-2G.md").read_text(encoding="utf-8").partition("## Calc")[0]
    tables = envelope[
        envelope.index("### Forward credit path") : envelope.index("### Confidence inputs")
    ]
    findings = _replace_once(findings, "### Confidence inputs", tables + "### Confidence inputs")
    findings = findings.replace(
        "Basis: annual.txt, page 2",
        "Basis: annual.txt, page 2; Financial foundation (CP-1); Downside (CP-2A)",
        1,
    )
    _, heading, closing = envelope.partition("## Calculations")
    text = envelope.partition("## Findings")[0] + findings + heading + closing
    spec = prepared.plan.instructions["CP-2G"]
    pinned = (tmp_path / "out" / spec.path).read_bytes()
    pin = f"\n\n{cpos_launch_forecast_check.CP2G_TAX_WC_CONTRACT}.".encode()
    unpinned = pinned.replace(TAX_WC_RULE.encode(), b"")
    assert pin in pinned and pin not in unpinned
    variants = {"pinned": pinned, "unpinned": unpinned, "after": unpinned + pin}
    check = checker(prepared.layout)

    def run(which: str, edit: Any = None) -> tuple[str, ...]:
        before, fence, after = text.partition(HEADING + "\n\n```json\n")
        payload, closer, rest = after.partition("\n```")
        block = json.loads(payload)
        if edit is not None:
            edit(block)
        reply = before + fence + json.dumps(block) + closer + rest
        judged = replace(task, instructions=variants[which], handoffs=handoffs)
        return _checked_handoff(judged, reply.encode(), check)

    return run


def _combined_only(block: dict[str, Any]) -> None:
    for key in NAMES:
        del block["base_drivers"][key]


def test_the_proof_reply_with_separate_drivers_is_accepted_whatever_the_pin(accept):
    assert [accept(which) for which in ("pinned", "unpinned", "after")] == [()] * 3


def test_a_combined_only_reply_is_sent_back_only_where_the_instruction_carries_the_pin(accept):
    (issue,) = accept("pinned", _combined_only)
    assert "both state a CP-1 amount" in issue and all(name in issue for name in NAMES)
    assert accept("unpinned", _combined_only) == ()
    # The pin text after METHOD_MARK is the method's own text: the instruction is unpinned.
    assert accept("after", _combined_only) == ()


def _cp1_reporting_the_first_forecast_year() -> str:
    """The synthetic CP-1 with a one-unit FY2026 column: the forecast's first year is reported."""
    cp1 = _cp1("FY2025", "twelve")
    cp1 = cp1.replace("| Line item | FY2025 |", "| Line item | FY2025 | FY2026 |")
    cp1 = cp1.replace("| --- | --- | --- | --- | --- |", "| --- | --- | --- | --- | --- | --- |")
    cp1 = re.sub(r"^(\| \w+ \| [^|]+ \|)(?= [^|]+ \| USD)", r"\1 1 |", cp1, flags=re.MULTILINE)
    return cp1.replace(
        "| FY2025 | 2024-07-01 | 2025-06-30 |",
        "| FY2025 | 2024-07-01 | 2025-06-30 |\n| FY2026 | 2025-07-01 | 2026-06-30 |",
    )


def test_a_reported_year_and_a_missing_split_are_corrected_in_one_answer():
    cp1 = _cp1_reporting_the_first_forecast_year()
    found = _all(_answer(split=None), cp1=cp1)
    assert len(found) == 2
    assert "CP-1 reports FY2026" in found[0]
    assert all(name in found[1] for name in NAMES)
    # Unpinned, the same answer gets the reported-year correction alone.
    assert _all(_answer(split=None), cp1=cp1, pinned=False) == (found[0],)


def _unnamed(document: dict[str, Any]) -> None:
    """No base amount names its CP-1 cell (a block that names none is read, then sent back)."""
    for operand in document["base"].values():
        operand.pop("row", None), operand.pop("period", None)


@pytest.mark.parametrize(
    ("make", "cp1", "follow"),
    [
        (lambda: _combine(_answer()), COMBINED_CP1, lambda d: _renamed(_follow_none(d))),
        (
            lambda: _combine(_answer(split=None, scope=SCOPE_WITH_REASON)),
            COMBINED_CP1,
            lambda d: _renamed(_follow_none(d)),
        ),
        (_answer, None, _renamed),
    ],
    ids=["combined CP-1, drivers", "combined CP-1, the reason", "separate CP-1, drivers"],
)
def test_an_amount_that_names_no_cell_is_sent_back_to_name_it_and_to_pick_a_route(
    make, cp1, follow
):
    # CP-1 may print the two apart or together; an amount that names no cell proves neither, so the
    # answer is told to name its cells and given both routes.
    document = make()
    _unnamed(document)
    found = _all(document, cp1=cp1)
    assert len(found) == 2 and "must name the row and period" in found[0]
    _has(found[1], APART, NOT, KEEP, LINE)
    assert _all(follow(document), cp1=cp1) == ()


# --- the check, pinned -------------------------------------------------------------------------


def test_a_complete_split_raises_nothing():
    assert _all(_answer()) == ()
    assert _split(_answer()) == ()


@pytest.mark.parametrize("extra", [(), (REASON,), (REASON + "  ",)])
def test_combined_only_with_no_reason_is_sent_back_naming_both_drivers(extra):
    document = _answer(split=None, scope=(SYNTHETIC, *extra))
    _without_wc_operand(document)
    (issue,) = _split(document)
    assert REASON in issue and "scope_limits" in issue and all(n in issue for n in NAMES)


def test_combined_only_with_a_reason_is_accepted_when_an_operand_is_missing():
    document = _answer(split=None, scope=(SYNTHETIC, REASON + "CP-1 prints no movement."))
    _without_wc_operand(document)
    assert _split(document) == ()
    assert _all(document) == ()


def test_combined_only_with_a_reason_is_refused_when_both_operands_have_amounts():
    (issue,) = _split(_answer(split=None, scope=(SYNTHETIC, REASON + "Not material.")))
    assert "both" in issue and "CP-1" in issue


@pytest.mark.parametrize("which", NAMES)
@pytest.mark.parametrize("with_reason", [False, True])
def test_a_lone_component_is_sent_back_whatever_scope_limits_says(which, with_reason):
    scope = (SYNTHETIC, REASON + "Why.") if with_reason else (SYNTHETIC,)
    document = _answer(split=None, scope=scope)
    document["base_drivers"][which] = _driver("0.10", "0.10", "0.10")
    (issue,) = _split(document)
    assert "only" in issue and all(name in issue for name in NAMES)
    # Both CP-1 amounts are stated, so the reason line is no way out: the split is due, and any
    # reason line already there is to go.
    _has(issue, KEEP, absent=(APART, NOT))


def test_a_lone_component_where_cp1_lacks_an_amount_is_given_both_routes():
    document = _answer(split=None)
    document["base_drivers"]["cash_tax_pct_revenue"] = _driver("0.10", "0.10", "0.10")
    _without_wc_operand(document)
    (issue,) = _split(document)
    _has(issue, APART, NOT, LINE)


@pytest.mark.parametrize(
    "case",
    [
        {"cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05")},
        {"working_capital_pct_revenue": _driver("0.07", "0.07", "0.07")},
    ],
)
def test_a_case_that_gives_a_component_when_the_base_gives_neither_is_sent_back(case):
    document = _answer(
        split=None, scope=(SYNTHETIC, REASON + "CP-1 prints no movement."), case=case
    )
    _without_wc_operand(document)
    (issue,) = _split(document)
    assert "upside_drivers" in issue


def test_a_case_that_gives_all_three_raises_nothing():
    case = {
        "cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05"),
        "working_capital_pct_revenue": _driver("0.06", "0.06", "0.06"),
        "tax_wc_pct_revenue": _driver("0.11", "0.11", "0.11"),
    }
    assert _all(_answer(case=case)) == ()


@pytest.mark.parametrize("line", ["tax", "working_capital"])
def test_a_null_written_line_with_both_drivers_and_revenue_is_sent_back(line):
    document = _answer()
    _null_line(document, line)
    (issue,) = _split(document)
    assert "forecast_lines" in issue


def test_null_lines_with_a_reason_are_right_when_base_revenue_is_missing():
    assert _all(_answer(revenue=None)) == ()
    assert _split(_answer(revenue=None)) == ()


@pytest.mark.parametrize("filled", [("tax",), ("working_capital",), ("tax", "working_capital")])
@pytest.mark.parametrize("case", ["REFERENCE", "DOWNSIDE"])
def test_an_amount_in_a_written_line_is_sent_back_when_base_revenue_is_missing(filled, case):
    document = _answer(revenue=None)
    for key in filled:
        _fill_line(document, key, case)
    (issue,) = _split(document)
    assert "null" in issue and case in issue and "revenue" in issue


def test_zero_base_revenue_is_an_amount_so_zero_lines_are_accepted():
    document = _answer(revenue="0")
    for year in document["forecast_lines"]:
        year["lines"] |= _lines("0", "0")
    cp1 = _cp1("FY2025", "twelve").replace("| revenue | 1000 |", "| revenue | 0 |")
    assert _all(document, cp1=cp1) == ()


def test_a_declined_forecast_raises_nothing():
    document = _answer(split=None)
    for driver in document["base_drivers"].values():
        driver["values"] = [None, None, None]
    document.pop("forecast_lines")
    assert _all(document) == ()


# --- one correction, taken once, is enough ----------------------------------------------------


def test_combined_driver_only_with_null_lines_where_cp1_prints_both_is_sent_to_the_split():
    document = _answer(split=None)
    for entry in document["forecast_lines"]:
        entry["lines"] = _lines(None, None)
    issue = _only(document)
    _has(
        issue,
        "`base_drivers` gives neither",
        "is null for REFERENCE 2026",
        "no reason is accepted",
        KEEP,
        absent=(APART, NOT),
    )
    assert _all(_follow_split(document)) == ()


def test_a_lone_driver_with_the_reason_line_is_sent_to_the_split_and_the_line_goes():
    document = _lone(_answer(split=None, scope=SCOPE_WITH_REASON))
    issue = _only(document)
    _has(
        issue,
        "`base_drivers` gives only `cash_tax_pct_revenue`",
        "a `scope_limits` line starts",
        KEEP,
        absent=(APART, NOT),
    )
    assert _all(_follow_split(document)) == ()


def test_a_lone_driver_where_cp1_lacks_an_operand_is_corrected_either_way():
    document = _lone(_answer(split=None))
    _without_wc_operand(document)
    _has(_only(document), "gives only", APART, NOT, KEEP, LINE)
    assert _all(_follow_split(document)) == ()
    assert _all(_follow_none(document)) == ()


def test_both_drivers_with_the_reason_line_are_told_to_drop_the_line_only():
    document = _answer(scope=SCOPE_WITH_REASON)
    _has(_only(document), "a `scope_limits` line starts", KEEP, absent=(APART, NOT))
    assert _all(_follow_split(document)) == ()


def test_combined_driver_only_without_the_reason_and_an_operand_is_told_to_add_the_line():
    document = _answer(split=None)
    _without_wc_operand(document)
    _has(_only(document), LINE, absent=(APART, KEEP))
    assert _all(_follow_none(document)) == ()


@pytest.mark.parametrize(
    "make",
    [
        lambda: _combine(_answer()),
        lambda: _combine(_answer(scope=SCOPE_WITH_REASON)),
        lambda: _combine(_answer(split=None, scope=SCOPE_WITH_REASON)),
    ],
    ids=["drivers", "drivers and the reason", "no driver and the reason"],
)
def test_one_combined_cell_is_given_both_routes_and_the_none_route_is_accepted(make):
    document = make()
    issue = _only(document, COMBINED_CP1)
    _has(
        issue,
        "name one CP-1 cell (row `taxes and wc`, period `FY2025`)",
        APART,
        NOT,
        NULLS,
        LINE,
    )
    assert _all(_follow_none(document), cp1=COMBINED_CP1) == ()


def test_following_the_none_route_for_one_combined_cell_writes_no_tax_or_working_capital():
    document = _follow_none(_combine(_answer()))
    files = cpos_forecast.model_files(COMBINED_CP1.encode(), _forecast_text(document).encode())
    years = json.loads(files["forecast_exact.json"])["written_forecast"]["years"]
    assert years
    assert all(y["lines"][k]["amount"] is None for y in years for k in ("tax", "working_capital"))


@pytest.mark.parametrize(
    ("field", "case"), [("upside_drivers", "UPSIDE"), ("downside_drivers", "DOWNSIDE_DRIVERS")]
)
def test_a_case_giving_a_component_where_the_split_is_unsupported_goes_with_its_entries(
    field, case
):
    document = _unsupported(field, case, {"cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05")})
    issue = _only(document, COMBINED_CP1)
    _has(issue, f"`{field}` gives `cash_tax_pct_revenue`", EMPTY, absent=(APART, KEEP))
    after = _follow_none(document)
    assert _all(after, cp1=COMBINED_CP1) == ()
    assert after[field] is None
    # The shock's own DOWNSIDE entries stay.
    assert {e["case"] for e in after["forecast_lines"]} == {"REFERENCE", "DOWNSIDE"}


@pytest.mark.parametrize(
    ("field", "case"),
    [(None, ""), ("upside_drivers", "UPSIDE"), ("downside_drivers", "DOWNSIDE_DRIVERS")],
)
def test_an_unsupported_split_with_a_combined_cp1_is_accepted_with_or_without_a_combined_case(
    field, case
):
    drivers = {"tax_wc_pct_revenue": _driver("0.12", "0.12", "0.12")}
    assert _all(_unsupported(field, case, drivers), cp1=COMBINED_CP1) == ()


def test_a_complete_split_with_the_working_capital_operand_missing_is_accepted():
    document = _answer()
    _without_wc_operand(document)
    assert _all(document) == ()


def test_a_case_that_gives_two_of_the_three_and_adds_up_is_accepted():
    # Cash tax 3% and working capital 7% add up to the base's combined 10%.
    case = {
        "cash_tax_pct_revenue": _driver("0.03", "0.03", "0.03"),
        "working_capital_pct_revenue": _driver("0.07", "0.07", "0.07"),
    }
    document = _answer(case=case)
    for entry in document["forecast_lines"]:
        if entry["case"] == "UPSIDE":
            year = YEARS.index(entry["year"])
            entry["lines"] = _lines(SHIFT_TAX_LINES[year], SHIFT_WC_LINES[year])
    assert _all(document) == ()


def test_a_case_giving_cash_tax_alone_beside_the_base_split_is_refused_by_the_parser():
    case = {"cash_tax_pct_revenue": _driver("0.05", "0.05", "0.05")}
    (issue,) = _all(_answer(case=case))
    assert "must sum exactly" in issue


# --- publication -------------------------------------------------------------------------------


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


def test_a_small_tax_is_published_whole_in_each_year_and_written_at_twelve_decimals():
    # Revenue 100 grows 0.01% a year: 100.01, 100.020001 and 100.0300030001. A tax share of 0.01% of
    # each is 0.010001, 0.0100020001 and 0.01000300030001; the third written at the twelfth decimal
    # is 0.010003000300.
    cp1 = _cp1("FY2025", "twelve").replace("| revenue | 1000 |", "| revenue | 100 |")
    document = _answer(split=("0.0001", "0"), revenue="100")
    drivers = document["base_drivers"]
    drivers["revenue_growth"] = _driver("0.0001", "0.0001", "0.0001")
    drivers["tax_wc_pct_revenue"] = _driver("0.0001", "0.0001", "0.0001")
    written = ("0.010001", "0.0100020001", "0.010003000300")
    for year in document["forecast_lines"]:
        year["lines"] |= _lines(written[YEARS.index(year["year"])], "0")
    files = cpos_forecast.model_files(cp1.encode(), _forecast_text(document).encode())
    years = json.loads(files["forecast_exact.json"])["outputs"]["REFERENCE"]["years"]
    assert [y["cash_tax"]["amount"] for y in years] == [
        "0.010001",
        "0.0100020001",
        "0.01000300030001",
    ]
    assert _all(document, cp1=cp1) == ()


# --- one cell read as two, a stale disclaimer, and cases when the split is unsupported -------


def _one_combined_cell(document: dict[str, Any], row: str = "taxes") -> None:
    """Both operands name the one cell printing 20 (the working-capital operand is its reverse)."""
    document["base"]["taxes"].update(row="taxes", period="FY2025", amount="20")
    document["base"]["wc"].update(row=row, period="FY2025", amount="-20")


@pytest.mark.parametrize("row", ["taxes", "**taxes**", " `taxes` "])
def test_one_combined_cell_named_twice_is_neither_cash_tax_nor_working_capital(row):
    document = _answer()
    _one_combined_cell(document, row)
    (issue,) = _split(document)
    assert "name one CP-1 cell" in issue and "`base.taxes`" in issue


def test_two_different_cells_holding_equal_amounts_are_not_one_cell():
    document = _answer()
    document["base"]["wc"]["amount"] = "20"
    cp1 = _cp1("FY2025", "twelve").replace("| wc | (10) |", "| wc | (20) |")
    assert _split(document, cp1) == ()


def test_a_disclaimer_that_the_split_was_not_made_contradicts_separate_drivers():
    stale = (SYNTHETIC, REASON + "CP-1 prints no movement.")
    (issue,) = _split(_answer(scope=stale))
    _has(issue, "a `scope_limits` line starts", KEEP)
    assert _split(_answer()) == ()


def test_an_unsupported_split_accepts_a_case_that_changes_only_the_combined_driver(accept):
    def unsupported(block: dict[str, Any]) -> None:
        _combined_only(block)
        for key in ("taxes", "wc"):
            block["base"][key] = {"amount": None, "reason": "CP-1 prints one combined figure."}
        block["scope_limits"].append(REASON + "CP-1 prints one combined taxes and wc figure.")
        block["upside_drivers"] = {"tax_wc_pct_revenue": _driver("0.12", "0.12", "0.12")}
        none = {"amount": None, "reason": "Only the combined driver is given."}
        for entry in block["forecast_lines"]:
            entry["lines"] |= {"tax": none, "working_capital": none}
        block["forecast_lines"] += [
            {**e, "case": "UPSIDE"} for e in block["forecast_lines"] if e["case"] == "REFERENCE"
        ]

    # The upside is not in the proof reply's tables, so only the inputs block is judged here.
    assert accept("pinned", unsupported) == ()
    assert accept("unpinned", unsupported) == ()


def test_the_case_sentence_gives_the_exception_only_when_the_base_gives_both():
    assert (
        "When the base gives both, a case that changes any of the three states all three, as the "
        "exception to stating only what differs; when it gives neither, a case may change "
        "`tax_wc_pct_revenue` alone."
    ) in FORECAST_BLOCK
    assert "As the exception to stating only what differs, a case that changes any" not in (
        FORECAST_BLOCK
    )
