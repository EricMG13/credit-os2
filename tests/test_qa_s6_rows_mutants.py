"""Forecast acceptance and delivery checks against literal, hand-calculated answers."""

import json
from collections.abc import Callable
from decimal import ROUND_UP, Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_forecast import ForecastInputs, Shock, _stated_block
from deploy_workflow.owners.cpos_forecast_rows import (
    Block,
    Cases,
    Unit,
    row_findings,
    withhold_problems,
)
from deploy_workflow.owners.cpos_launch_forecast_check import (
    decline_issues,
    rows_issues,
    rows_marked,
    stressed_interest_issue,
)
from tests.test_qa_s6_rows import (
    CP2A,
    HEADING,
    MARKED,
    MARKER,
    T2DS3,
    _ak28,
    _ak29,
    _join,
    _replace_once,
    _task,
)

USD = Unit("USD", 1)
TABLES = """### T2H.4
| Period | Case | FCF |
| --- | --- | --- |
| FY2025 | Base | 100 |

### T2H.5
| Period | Case | Interest | Closing debt/cash |
| --- | --- | --- | --- |
| FY2025 | Base | 1000 | 2000 / 1000 |

### T2H.6
| Period | Case | Gross/net leverage | Coverage |
| --- | --- | --- | --- |
| FY2025 | Base | 4x / 2x | 3x |
"""
NO_DOWNSIDE = "the block states no downside case, but T2H.4, T2H.5 or T2H.6 holds Downside figures"
DISCLOSE_STRESS = (
    "Forecast inputs: write \"The downside's interest was not checked against the "
    'stress case." as the first line of `scope_limits`.'
)
NULL_ADVICE = (
    " If you set `downside_shock` to null, do one of two things. Either state `downside_drivers`, "
    "restate the Downside rows of T2H.4, T2H.5 and T2H.6 and the Downside ratios in the Coverage "
    "table from those drivers without the shock, and give `forecast_lines` one "
    "`DOWNSIDE_DRIVERS` entry per forecast year; or set `downside_drivers` to null too, remove "
    "those rows and any `DOWNSIDE_DRIVERS` entries, and write those ratios as "
    "`Not supplied: <reason>`. Either way remove the `DOWNSIDE` entries. "
    "If the block has no `forecast_lines`, do not add it."
)


def edit_block(text: str, edit: Callable[[dict[str, Any]], None]) -> str:
    """Apply the fixture-editing pattern in test_qa_s6_rows_fixes to the inputs only."""
    head, fenced = text.split(HEADING, 1)
    block = json.loads(fenced.split("```")[1].removeprefix("json"))
    edit(block)
    return _join(head.removeprefix("## Findings\n"), block)


def _published(**edits: str | None) -> Cases:
    """One year of published cells at the row checker's input boundary, in millions."""
    amounts = {
        "fcf": "100",
        "interest": "1000",
        "closing_debt": "2000",
        "closing_cash": "1000",
        "total_leverage": "4",
        "net_leverage": "2",
        "coverage": "3",
    } | edits
    return {"REFERENCE": [{metric: {"amount": value} for metric, value in amounts.items()}]}


@pytest.mark.parametrize(
    ("written", "amount", "different", "unread"),
    [
        ("1001", "1000", [], []),
        ("-1000", "1000", ["FY2025 Base interest -1000 against 1,000"], []),
        ("1000", None, ["FY2025 Base interest 1000 against Not calculable"], []),
        ("N/A: missing", None, [], []),
        ("1000×", "1000", [], ["T2H.5 FY2025 Base: interest: `1000×` is not a figure"]),
        (
            "XYZm 1000",
            "1000",
            [],
            ["T2H.5 FY2025 Base: interest: `XYZm 1000` is not a figure"],
        ),
        (
            "USD 1_000",
            "1000",
            [],
            ["T2H.5 FY2025 Base: interest: `USD 1_000` has an unreadable unit"],
        ),
        (
            "1000 USD x",
            "1000",
            [],
            ["T2H.5 FY2025 Base: interest: `1000 USD x` has an unreadable unit"],
        ),
        ("a" * 80, "1000", [], [f"T2H.5 FY2025 Base: interest: `{'a' * 80}` is not a figure"]),
        (
            "a" * 80 + "b",
            "1000",
            [],
            [f"T2H.5 FY2025 Base: interest: `{'a' * 80}...` is not a figure"],
        ),
    ],
)
def test_money_cell(
    written: str, amount: str | None, different: list[str], unread: list[str]
) -> None:
    text = TABLES.replace("| 1000 |", f"| {written} |")
    assert row_findings(text, (2025,), _published(interest=amount), USD) == (different, unread)


@pytest.mark.parametrize(
    ("written", "amount", "different", "unread"),
    [
        ("3×", "3", [], []),
        ("3X", "3", [], []),
        ("3XX", "3", [], ["T2H.6 FY2025 Base: coverage: `3XX` is not a figure"]),
        ("N/A", "3", ["FY2025 Base coverage N/A against 3.0x"], []),
        ("9.9x", "2.25", ["FY2025 Base coverage 9.9x against 2.2x"], []),
        ("(30x", "-3", [], ["T2H.6 FY2025 Base: coverage: `(30x` is not a figure"]),
        ("(30)", "-30", [], []),
        ("USD 3x", "3", [], ["T2H.6 FY2025 Base: coverage: `USD 3x` is not a figure"]),
        (
            "2." + "0" * 39 + "x",
            "3",
            ["FY2025 Base coverage 2." + "0" * 39 + "x against 3." + "0" * 38 + "x"],
            [],
        ),
    ],
)
def test_multiple(written: str, amount: str, different: list[str], unread: list[str]) -> None:
    text = TABLES.replace("| 3x |", f"| {written} |")
    with localcontext(rounding=ROUND_UP):
        assert row_findings(text, (2025,), _published(coverage=amount), USD) == (different, unread)


@pytest.mark.parametrize(
    ("cell", "debt", "cash", "different", "unread"),
    [
        (
            "Not calculable (why [source] / Not calculable: absent) / 900",
            None,
            "1000",
            ["FY2025 Base closing cash 900 against 1,000"],
            [],
        ),
        ("Not calculable: maturity 6/ 30", None, None, [], []),
        (
            "Not calculable: no debt / N/A",
            None,
            "1000",
            ["FY2025 Base closing cash N/A against 1,000.0"],
            [],
        ),
        ("2000", "2000", "1000", [], ["T2H.5 FY2025 Base: `2000` does not hold 2 figures"]),
        *[
            (
                dash,
                None,
                None,
                [],
                [
                    f"T2H.5 FY2025 Base: closing debt: `{dash}` is not a figure",
                    f"T2H.5 FY2025 Base: closing cash: `{dash}` is not a figure",
                ],
            )
            for dash in ("–", "—", "−")
        ],
    ],
)
def test_debt_cash_pair(
    cell: str, debt: str | None, cash: str | None, different: list[str], unread: list[str]
) -> None:
    text = TABLES.replace("2000 / 1000", cell)
    assert row_findings(text, (2025,), _published(closing_debt=debt, closing_cash=cash), USD) == (
        different,
        unread,
    )


@pytest.mark.parametrize(
    ("headers", "cells", "unread"),
    [
        ("Interest payable", "1000", []),
        ("Interest, USD m, USD millions | Interest payable", "1000 | 900", []),
        ("Interest (cash basis) , USD m | Interest payable", "1000 | 900", []),
        ("Interest (USD m) | Interest, cash millions", "1000 | 900", []),
        ("Interest (USD m) | Interest, accrual", "1000 | 900", []),
        ("Interest (USD m) | Interest, USD accrual", "1000 | 900", []),
        (
            "Interest | Interest (USD m) | Interest payable",
            "1000 | 900 | 800",
            ["T2H.5 has 2 `interest` columns"],
        ),
        (
            "Interest (LTM USD per year)",
            "1000",
            ["T2H.5 FY2025 Base: interest: `Interest (LTM USD per year)` has an unreadable unit"],
        ),
    ],
)
def test_interest_column(headers: str, cells: str, unread: list[str]) -> None:
    header = "| Period | Case | Interest | Closing debt/cash |\n| --- | --- | --- | --- |"
    separator = "| --- " * (4 + headers.count("|")) + "|"
    text = TABLES.replace(header, f"| Period | Case | {headers} | Closing debt/cash |\n{separator}")
    text = text.replace("| 1000 |", f"| {cells} |")
    assert row_findings(text, (2025,), _published(), USD) == ([], unread)


@pytest.mark.parametrize(
    ("heading", "currency", "scale", "amount", "unread"),
    [
        ("Interest (last 12m)", "USD", 1000, "1", []),
        ("Interest (last 12m, k)", "USD", 1000, "1", []),
        (
            "Interest (k)",
            None,
            1,
            "1000",
            [
                (
                    "T2H.5 FY2025 Base: interest: `1000` uses unspecified currency thousands; "
                    "the block uses unspecified currency millions"
                )
            ],
        ),
        (
            "Interest (k)",
            "USD",
            1,
            "1000",
            ["T2H.5 FY2025 Base: interest: `1000` uses USD thousands; the block uses USD millions"],
        ),
    ],
)
def test_interest_units(
    heading: str, currency: str | None, scale: int, amount: str, unread: list[str]
) -> None:
    text = TABLES.replace("| Interest |", f"| {heading} |")
    cases = _published(
        fcf="0.1" if scale == 1000 else "100",
        interest=amount,
        closing_debt="2" if scale == 1000 else "2000",
        closing_cash="1" if scale == 1000 else "1000",
    )
    assert row_findings(text, (2025,), cases, Unit(currency, scale)) == ([], unread)


@pytest.mark.parametrize(
    ("cell", "unread"),
    [("N/A", []), ("8%", [NO_DOWNSIDE]), ("2.5×", [NO_DOWNSIDE]), ("USD 2m", [NO_DOWNSIDE])],
)
def test_unmodelled_downside_excludes_period_and_case(cell: str, unread: list[str]) -> None:
    text = TABLES.replace(
        "| FY2025 | Base | 100 |", f"| FY2025 | Base | 100 |\n| 2025 | Downside | {cell} |"
    )
    assert row_findings(text, (2025,), _published(), USD) == ([], unread)


@pytest.mark.parametrize(
    ("name", "replacement", "unread"),
    [
        ("Period", "Label", ["T2H.4 has no `period` column"]),
        ("Case", "Label", ["T2H.4 has no `case` column"]),
        ("Period", "Period (100% of FY)", []),
    ],
)
def test_coordinate_column(name: str, replacement: str, unread: list[str]) -> None:
    header = "| Period | Case | FCF |"
    text = _replace_once(TABLES, header, header.replace(name, replacement))
    assert row_findings(text, (2025,), _published(), USD) == ([], unread)


@pytest.mark.parametrize(
    ("base", "want"),
    [
        (None, ["`rate_increase_base` is not stated"]),
        ("1,001", []),
        ("unknown", ["`rate_increase_base` unknown is not a figure"]),
        (
            "999",
            [
                (
                    "`rate_increase_base` 999.0 differs from your forecast's first-year cash "
                    "interest before the shock, 1,010.0"
                )
            ],
        ),
    ],
)
def test_delivery_stress_basis(base: str | None, want: list[str]) -> None:
    # An explicit downside-driver case has 1,010 of unshocked interest, versus Base's 1,000.
    # At the integer boundary, 1,001 matches Base to one unit in the last place.
    use_downside_drivers = base == "999"
    cases = _published()
    text = TABLES
    if use_downside_drivers:
        cases["DOWNSIDE_DRIVERS"] = _published(interest="1010")["REFERENCE"]
        text = (
            text.replace("| Base | 100 |", "| Base | 100 |\n| FY2025 | Downside | 100 |")
            .replace(
                "| Base | 1000 | 2000 / 1000 |",
                "| Base | 1000 | 2000 / 1000 |\n| FY2025 | Downside | 1010 | 2000 / 1000 |",
            )
            .replace(
                "| Base | 4x / 2x | 3x |",
                "| Base | 4x / 2x | 3x |\n| FY2025 | Downside | 4x / 2x | 3x |",
            )
        )
    assert withhold_problems(text, Block((2025,), USD, True, base), cases) == want


def test_delivery_lists_both_differences_and_honours_the_blocked_gate() -> None:
    text = TABLES.replace("2000 / 1000", "2100 / 1200")
    block = Block((2025,), USD, False, None)
    assert withhold_problems(text, block, _published()) == [
        (
            "rows differ from the forecast the inputs block defines: "
            "FY2025 Base closing debt 2100 against 2,000, "
            "FY2025 Base closing cash 1200 against 1,000"
        )
    ]
    assert withhold_problems("---\nmodule_status: Blocked\n---\n", block, _published()) == [
        "the CP-2G handoff is blocked"
    ]


@pytest.mark.parametrize(
    ("downside", "scenarios", "expected"),
    [
        (
            ("0.2000", "0.3420"),
            (),
            (
                (
                    "Forecast inputs: `downside_shock` `ebitda_decline` 0.3 is not CP-2A's "
                    "Downside row's 0.2000. Copy it unchanged from the row of CP-2A's table T2DS.1 "
                    "whose `Designation` is `Downside`."
                ),
            ),
        ),
        (
            None,
            tuple((f"0.0{i}", "0") for i in range(1, 9)),
            (
                (
                    "Forecast inputs: `ebitda_decline` 0.3 is not a CP-2A scenario. CP-2A's table "
                    "T2DS.1 states these declines: 0.01; 0.02; 0.03; 0.04; 0.05; 0.06; 0.07; 0.08. "
                    "Copy one or set `downside_shock` to null." + NULL_ADVICE
                ),
            ),
        ),
        (
            None,
            tuple((f"0.0{i}", "0") for i in range(1, 10)),
            (
                (
                    "Forecast inputs: `ebitda_decline` 0.3 is not a CP-2A scenario. CP-2A's table "
                    "T2DS.1 states these declines: 0.01; 0.02; 0.03; 0.04; 0.05; 0.06; 0.07; 0.08; "
                    "and 1 more. Copy one or set `downside_shock` to null." + NULL_ADVICE
                ),
            ),
        ),
    ],
)
def test_decline_refusal(
    downside: tuple[str, str] | None,
    scenarios: tuple[tuple[str, str], ...],
    expected: tuple[str, ...],
) -> None:
    assert (
        decline_issues(Shock(ebitda_decline="0.3", rate_increase="0"), downside, scenarios)
        == expected
    )


def _inputs(text: str) -> ForecastInputs:
    return _stated_block(text, "CP-2G", False)[0]


def _stress_register(
    header: str = "s02", cell: str = "1,554.0", label: str = "Stressed cash interest"
) -> str:
    return (
        T2DS3.replace("| s02 |", f"| {header} |")
        .replace("1,554.0", cell)
        .replace("Stressed cash interest", label)
    )


def _stress_refusal(product: str, stated: str) -> tuple[str, ...]:
    issue = (
        "Forecast inputs: applying `rate_increase` to your forecast's first-year cash "
        f"interest gives {product}, but CP-2A's stressed cash interest is {stated}. "
        "Restate `rate_increase` over your own `rate_increase_base` so that the product "
        "is CP-2A's figure. If that needs an increase below 0 or above 1, set "
        "`downside_shock` to null and state the downside in `downside_drivers`." + NULL_ADVICE
    )
    return (issue,)


@pytest.mark.parametrize(
    ("forward", "rate", "register", "expected"),
    [
        ("1525.1", "0.05", T2DS3, _stress_refusal("1,601.4", "1,554.0")),
        ("1500", "0.036", _stress_register(header="S02: Severe", cell="1,554.1"), ()),
        ("1500", "0.036", _stress_register(header="s09"), (DISCLOSE_STRESS,)),
        (
            "1500.01",
            "0.036",
            _stress_register(cell="1,554,000", label="Stressed cash interest [USD thousands]"),
            _stress_refusal("1,554.010", "1,554.000"),
        ),
        *[
            ("1500", "0.036", _stress_register(label=label), (DISCLOSE_STRESS,))
            for label in (
                "Stressed cash interest (adjusted)",
                "Stressed cash interest [adjusted]",
                "Stressed cash interest (last 12m)",
            )
        ],
    ],
)
def test_stressed_interest_refusal(
    tmp_path: Path,
    forward: str,
    rate: str,
    register: str,
    expected: tuple[str, ...],
) -> None:
    def set_stress(block: dict[str, Any]) -> None:
        block["downside_shock"]["rate_increase"] = rate
        block["scope_limits"] = []

    text = edit_block(_ak28(base=forward), set_stress)
    with localcontext(prec=5):
        assert (
            stressed_interest_issue(
                _task(tmp_path, MARKED, "", CP2A + register),
                _inputs(text),
                _published(interest=forward),
            )
            == expected
        )


def test_acceptance_reports_all_row_errors_and_repair_advice(tmp_path: Path) -> None:
    text, cp1 = _ak29(cell="24793", base="1540")
    text = (
        text.replace("24306 / 1828.499038", "24306 / unavailable", 1)
        .replace("1545.146500", "unknown", 1)
        .replace("1354.303300", "1400", 1)
    )
    assert rows_issues(_task(tmp_path, MARKED, cp1), text, _inputs(text)) == (
        (
            "Forecast inputs: `rate_increase_base` 1,540.0 differs from your forecast's first-year "
            "cash interest before the shock, 1,545.1. State your first forecast year's "
            "cash interest before the shock."
        ),
        (
            "Forecast inputs: rows differ from the forecast your inputs block defines: "
            "FY2025 Base FCF 1400 against 1,354, FY2025 Base closing debt 24793 against 24,306. "
            "rows could not be checked: T2H.5 FY2025 Base: interest: `unknown` is not a figure; "
            "T2H.5 FY2025 Downside: closing cash: `unavailable` is not a figure. "
            "Correct T2H.4, T2H.5, T2H.6 or the inputs block so that every Base and Downside row "
            "is readable and follows the forecast."
        ),
    )


def test_acceptance_requests_schema_two(tmp_path: Path) -> None:
    text, cp1 = _ak29(schema="cpos-forecast-inputs/1")
    assert rows_issues(_task(tmp_path, MARKED, cp1), text, _inputs(text)) == (
        (
            "Forecast inputs: set `schema_version` to `cpos-forecast-inputs/2` and, when "
            "`downside_shock` is stated, add `rate_increase_base` to it: your first forecast "
            "year's cash interest before the shock, in the block's unit."
        ),
    )


def test_acceptance_uses_millions_when_scale_is_unstated(tmp_path: Path) -> None:
    text, cp1 = _ak29()
    text = edit_block(text, lambda block: block.update(scale=None, currency=None))
    # 1,545.1465 × 1.0259 = 1,585.16579435, within 0.1 of the stated stress.
    cp2a = CP2A + T2DS3.replace("1,554.0", "1,585.2")
    assert rows_issues(_task(tmp_path, MARKED, cp1, cp2a), text, _inputs(text)) == ()


def test_acceptance_checks_rows_in_written_thousands(tmp_path: Path) -> None:
    text, cp1 = _ak29()

    def to_thousands(block: dict[str, Any]) -> None:
        block.update(scale=1000, currency="USD")
        for operand in block["base"].values():
            operand["amount"] = str(Decimal(operand["amount"]) * 1000)
        for facility in block["facilities"]:
            for key in ("balance", "annual_amortisation", "undrawn"):
                if facility.get(key) is not None:
                    facility[key] = str(Decimal(facility[key]) * 1000)
        for case in ("base_drivers", "upside_drivers", "downside_drivers"):
            for driver in ("dividends", "debt_repayment"):
                if block[case] and driver in block[case]:
                    values = block[case][driver]["values"]
                    values[:] = [None if v is None else str(Decimal(v) * 1000) for v in values]
        block["downside_shock"]["rate_increase_base"] = "1545146.5"

    text = edit_block(text, to_thousands)
    operating, _, rest = text.partition("### T2H.5")
    _, marker, block = rest.partition("### Forecast inputs")
    operating = operating.replace("FCF (USD m)", "FCF (USD thousands)")
    # The retained table already states the FCF figures. Convert its written millions to
    # thousands and supply only T2H.4, so the checker must ask for the two absent registers.
    rows = []
    for line in operating.splitlines():
        if line.startswith("| FY"):
            cells = line.split("|")
            cells[8] = f" {Decimal(cells[8]) * 1000} "
            line = "|".join(cells)
        rows.append(line)
    text = "\n".join(rows) + "\n" + marker + block
    (issue,) = rows_issues(_task(tmp_path, MARKED, cp1), text, _inputs(text))
    assert issue == (
        "Forecast inputs: rows could not be checked: the handoff has no T2H.5 register; "
        "the handoff has no T2H.6 register. Correct T2H.4, T2H.5, T2H.6 or the inputs block "
        "so that every Base and Downside row is readable and follows the forecast."
    )


def test_only_instruction_preamble_can_enable_the_contract(tmp_path: Path) -> None:
    instructions = f"{METHOD_MARK}first method\n\n{MARKER}.\n\n{METHOD_MARK}second method"
    assert not rows_marked(_task(tmp_path, instructions, ""))
