"""S6a T0: per-facility treatment (D659, D-A11), the answer key as tests.

The synthetic case and every expected value are written by hand from
`.superpowers/sdd/qa-root-cause/s6/CONTRACT-S6a.md` (millions, scale 1). Nothing here is computed
by production code or read back from its output. Base: revenue 1000, EBITDA 300, debt 600, cash
100, undrawn 50; three forecast years FY2026 to FY2028 (April to March); three facilities
(A repaid, B refinanced, C an expiring revolver), each maturing inside the second year.
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.quality_loop.test_d_orc_008_pins import _prepared

MARKER = "CP-2G facility treatment contract v1"
MATURITY = "2027-09-30"  # inside the second forecast year, 2027-04-01 to 2028-03-31
BEFORE_FORECAST = "2026-03-31"  # the day before the first forecast year starts

BASE_MILLIONS = {
    "revenue": 1000,
    "ebitda": 300,
    "interest": 36,
    "taxes": 20,
    "wc": 10,
    "capex": 40,
    "fcf": 194,
    "debt": 600,
    "cash": 100,
    "undrawn": 50,
}
PATHS = {
    "revenue_growth": "0",
    "ebitda_margin": "0.30",
    "capex_pct_revenue": "0.04",
    "tax_wc_pct_revenue": "0.10",
    "interest_rate": "0.06",
    "dividends": "0",
    "debt_repayment": "0",
}
YEARS = [
    {"year": 2026 + i, "start": f"{2026 + i}-04-01", "end": f"{2027 + i}-03-31"} for i in range(3)
]

# Hand-worked key, CONTRACT-S6a.md: REFERENCE case, one value per forecast year.
KEY_REFERENCE = {
    "interest": (33, 33, 18),
    "repayment": (0, 300, 0),
    "closing_debt": (600, 300, 300),
    "fcf": (127, 127, 142),
    "closing_cash": (227, 54, 196),
    "undrawn": (50, 0, 0),
    "liquidity": (277, 54, 196),
    "total_leverage": (2, 1, 1),
    "net_debt": (373, 246, 104),
}
# Per facility and year: (opening, interest, repaid, closing).
KEY_SCHEDULE = {
    "Term Loan A": ((300, 15, 0, 300), (300, 15, 300, 0), (0, 0, 0, 0)),
    "Senior Notes": ((300, 18, 0, 300), (300, 18, 0, 300), (300, 18, 0, 300)),
    "Revolving Credit Facility": ((0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0)),
}


def _text(millions: int, k: int, key: str = "") -> str:
    """How CP-1 prints a base amount: separators; a working capital outflow in brackets."""
    text = f"{millions * k:,}"
    return f"({text})" if key == "wc" else text


def _cp1(k: int = 1, extra: tuple[int, ...] = ()) -> str:
    """CP-1: the base operands, the facility terms and, in `extra`, further printed amounts."""
    unit = "USD thousands" if k == 1000 else "USD millions"
    rows = [
        f"| {key} | {_text(value, k, key)} | {unit} | Synthetic. | 10-K |"
        for key, value in BASE_MILLIONS.items()
    ]
    facilities = [
        f"| {name} | {_text(balance, k)} | {rate}% | {unit} |"
        for name, balance, rate in (
            ("Term Loan A", 300, "5.000"),
            ("Senior Notes", 300, "6.000"),
            ("Revolving Credit Facility", 0, "4.000"),
        )
    ]
    printed = [f"| {_text(amount, k)} | {unit} |" for amount in extra]
    return "\n".join(
        [
            "| Line item | FY2025 | Unit | Basis | Source |",
            "| --- | --- | --- | --- | --- |",
            *rows,
            "",
            "| Facility | Balance | Rate | Unit |",
            "| --- | --- | --- | --- |",
            *facilities,
            "",
            "| Further amount | Unit |",
            "| --- | --- |",
            *(printed or [f"| {_text(0, k)} | {unit} |"]),
            "",
        ]
    )


def _facility(
    name: str, balance: int, rate: str, maturity: str | None, k: int = 1, **new: Any
) -> dict[str, Any]:
    """A facility row as the block states it; `new` holds C1's keys (`treatment`, `undrawn`)."""
    row: dict[str, Any] = {
        "name": name,
        "balance": str(balance * k),
        "fixed_rate_pct": rate,
        "spread_pct": None,
        "floor_pct": None,
        "reference_rate": None,
        "annual_amortisation": None,
        "maturity": maturity,
    }
    for key, value in new.items():
        row[key] = None if value is None else str(value * k) if key == "undrawn" else value
    return row


def _facilities(k: int = 1) -> list[dict[str, Any]]:
    return [
        _facility("Term Loan A", 300, "5.000", MATURITY, k, treatment="repaid", undrawn=None),
        _facility("Senior Notes", 300, "6.000", MATURITY, k, treatment="refinanced", undrawn=None),
        _facility(
            "Revolving Credit Facility", 0, "4.000", MATURITY, k, treatment="expires", undrawn=50
        ),
    ]


def _old_facilities() -> list[dict[str, Any]]:
    """The same three facilities with none of the three new keys, as the base writes them."""
    return [
        _facility("Term Loan A", 300, "5.000", MATURITY),
        _facility("Senior Notes", 300, "6.000", MATURITY),
        _facility("Revolving Credit Facility", 0, "4.000", MATURITY),
    ]


def _block(facilities: list[dict[str, Any]], k: int = 1, **base_changes: Any) -> str:
    base: dict[str, Any] = {
        key: {"amount": _text(value, k).strip("()").replace(",", ""), "reason": None}
        | {"row": key, "period": "FY2025"}
        for key, value in BASE_MILLIONS.items()
    }
    base.update(base_changes)
    inputs: dict[str, Any] = {
        "schema_version": "cpos-forecast-inputs/1",
        "base": base,
        "base_drivers": {
            name: {
                "values": [value] * 3,
                "category": "Analyst Interpretation",
                "rationale": "Synthetic.",
                "limitation": None,
            }
            for name, value in PATHS.items()
        },
        "downside_shock": None,
        "years": YEARS,
        "facilities": facilities,
        "scope_limits": ["Synthetic; not analytical review."],
    }
    if k == 1000:
        inputs |= {"scale": 1000, "currency": "USD"}
    return f"### Forecast inputs (machine-readable)\n\n```json\n{json.dumps(inputs)}\n```\n"


def _exact(
    facilities: list[dict[str, Any]],
    k: int = 1,
    cp1: str | None = None,
    **base_changes: Any,
) -> dict[str, Any]:
    """`forecast_exact.json` as `model_files` publishes it for the block."""
    cp1_text = _cp1(k) if cp1 is None else cp1
    files = cpos_forecast.model_files(
        cp1_text.encode(), _block(facilities, k, **base_changes).encode()
    )
    return json.loads(files["forecast_exact.json"])


def _reference(exact: dict[str, Any], name: str) -> list[Decimal | None]:
    cells = [year[name]["amount"] for year in exact["outputs"]["REFERENCE"]["years"]]
    return [None if amount is None else Decimal(amount) for amount in cells]


def _limits_naming(exact: dict[str, Any], name: str) -> list[str]:
    return [limit for limit in exact["scope_limits"] if name in limit]


def _schedule(exact: dict[str, Any], name: str) -> list[tuple[Decimal, ...]]:
    (entry,) = (e for e in exact["facility_schedule"] if e["name"] == name)
    return [
        tuple(Decimal(year[k]) for k in ("opening", "interest", "repaid", "closing"))
        for year in entry["years"]
    ]


def test_c2_c3_reference_path_follows_the_hand_worked_key() -> None:
    exact = _exact(_facilities())
    for name, want in KEY_REFERENCE.items():
        assert _reference(exact, name) == [Decimal(v) for v in want], name


def test_c2_per_facility_schedule_follows_the_hand_worked_key() -> None:
    exact = _exact(_facilities())
    for name, years in KEY_SCHEDULE.items():
        want = [tuple(Decimal(v) for v in year) for year in years]
        assert _schedule(exact, name) == want, name


def test_c2_refinanced_facility_is_carried_and_its_limit_says_refinanced() -> None:
    exact = _exact(_facilities())
    notes = _schedule(exact, "Senior Notes")
    assert [year[3] for year in notes[1:]] == [Decimal(300), Decimal(300)]
    assert [year[1] for year in notes] == [Decimal(18)] * 3
    limits = _limits_naming(exact, "Senior Notes")
    assert any("refinanced" in limit for limit in limits)
    assert not any("assumed refinanced" in limit for limit in limits)


def test_c2_repaid_facility_limit_says_repaid_and_not_assumed_refinanced() -> None:
    limits = _limits_naming(_exact(_facilities()), "Term Loan A")
    assert any("repaid" in limit for limit in limits)
    assert not any("assumed refinanced" in limit for limit in limits)


def test_c3_expires_facility_limit_says_expires_and_its_undrawn_is_removed() -> None:
    exact = _exact(_facilities())
    limits = _limits_naming(exact, "Revolving Credit Facility")
    assert any("expires" in limit for limit in limits)
    assert not any("assumed refinanced" in limit for limit in limits)
    assert _reference(exact, "undrawn") == [Decimal(50), Decimal(0), Decimal(0)]


def _with(index: int, **changes: Any) -> list[dict[str, Any]]:
    facilities = _facilities()
    facilities[index] = {**facilities[index], **changes}
    return facilities


C2_REFUSALS = [
    pytest.param(_with(2, balance="100"), "Revolving Credit Facility", id="expires-drawn"),
    pytest.param(_with(1, maturity=None), "Senior Notes", id="treatment-without-maturity"),
    pytest.param(
        _with(0, maturity=BEFORE_FORECAST), "Term Loan A", id="repaid-before-the-forecast"
    ),
]


@pytest.mark.parametrize(("facilities", "name"), C2_REFUSALS)
def test_c2_a_facility_that_breaks_its_treatment_is_refused_naming_it(
    facilities: list[dict[str, Any]], name: str
) -> None:
    with pytest.raises(ValueError, match=name):
        _exact(facilities)


def test_c2_expires_without_undrawn_is_accepted_and_removes_none() -> None:
    """D1010 (was a refusal): null is always accepted; the revolver's 50 stays in liquidity."""
    exact = _exact(_with(2, undrawn=None))
    assert _reference(exact, "undrawn") == [Decimal(50), Decimal(50), Decimal(50)]


def test_c3_expiring_undrawn_above_the_base_undrawn_is_refused() -> None:
    facilities = _with(2, undrawn="60")
    with pytest.raises(ValueError, match="60") as refused:
        _exact(facilities, cp1=_cp1(extra=(60,)))
    assert "50" in str(refused.value)


def test_c3_missing_base_undrawn_keeps_every_years_undrawn_missing() -> None:
    reason = "CP-1 states no undrawn commitment in the base year."
    exact = _exact(_facilities(), undrawn={"amount": None, "reason": reason})
    cells = [year["undrawn"] for year in exact["outputs"]["REFERENCE"]["years"]]
    assert [cell["amount"] for cell in cells] == [None, None, None]
    assert all(cell["reason"] for cell in cells)


def test_c4_a_block_without_the_new_keys_is_published_as_the_base_publishes_it() -> None:
    exact = _exact(_old_facilities())
    assert _reference(exact, "closing_debt") == [Decimal(600)] * 3
    assert _reference(exact, "undrawn") == [Decimal(50)] * 3
    assert all("treatment" not in f and "undrawn" not in f for f in exact["facilities"])
    assert (
        "Term Loan A matures in FY2027 and is assumed refinanced; "
        "no repayment at maturity is modelled."
    ) in exact["scope_limits"]


def _task(tmp_path: Path, instructions: str) -> HandoffTask:
    run = _prepared(tmp_path, None)[0].plan.run  # the run record only; the check reads none of it
    return HandoffTask(run, "CP-2G", instructions.encode(), {}, {"CP-1": _cp1().encode()}, 1, ())


def _answer_missing_treatment() -> str:
    """CP-2G's answer: facility B states no `treatment`; A and C state theirs."""
    facilities = _facilities()
    del facilities[1]["treatment"]
    return _block(facilities)


def test_ak31_marked_instructions_send_back_a_facility_without_treatment(tmp_path: Path) -> None:
    task = _task(tmp_path, f"intro\n\n{MARKER}. state each facility's treatment.\n\n{METHOD_MARK}m")
    issues = _forecast_issues(task, _answer_missing_treatment())
    naming = [issue for issue in issues if "Senior Notes" in issue]
    assert len(naming) == 1
    assert "Term Loan A" not in naming[0]
    assert "Revolving Credit Facility" not in naming[0]
    for word in ("repaid", "refinanced", "expires", "maturity"):
        assert word in naming[0]
    for word in ("assumed", "default"):
        assert word not in naming[0].lower()


def test_ak31_unmarked_instructions_raise_no_treatment_issue(tmp_path: Path) -> None:
    task = _task(tmp_path, f"intro\n\n{METHOD_MARK}m")
    issues = _forecast_issues(task, _answer_missing_treatment())
    assert not any("Senior Notes" in issue for issue in issues)
    assert issues == ()


def test_c1_scale_1000_gives_the_same_millions_results() -> None:
    exact = _exact(_facilities(1000), k=1000)
    for name in ("interest", "repayment", "closing_debt", "undrawn"):
        assert _reference(exact, name) == [Decimal(v) for v in KEY_REFERENCE[name]], name


AK29_FIXTURE = Path(__file__).parent / "fixtures" / "qa_root_cause" / "s6" / "ak29_cp2g.md"
AK29_BASE_CELLS = (  # the block's own row labels, FY2024, as CP-1 prints them (USD millions)
    ("Net sales", "7,940"),
    ("EBITDA (Reported)", "3,813"),
    ("Cash Interest Paid", "(1,158)"),
    ("Cash paid for income taxes, net of refunds", "(539)"),
    ("Working-capital and other operating balance changes", "(302)"),
    ("Capital expenditures", "(165)"),
    ("Cash flow after capital expenditure", "1,880"),
    ("Total Debt", "24,880"),
    ("Cash & Equivalents", "6,261"),
    ("Undrawn committed facilities", "1,006"),
)


def _ak29_cp1(facilities: list[dict[str, Any]]) -> str:
    """CP-1 printing the base cells as the block names them and each facility's balance, rate
    terms and, for the two that state it, undrawn amount."""
    rows = [f"| {label} | {cell} | USD millions |" for label, cell in AK29_BASE_CELLS]
    terms = [
        f"| {f['name']} | {int(f['balance']):,} | "
        f"{f['fixed_rate_pct'] or f['spread_pct']}% | USD millions |"
        for f in facilities
    ]
    return "\n".join(
        [
            "| Line item | FY2024 | Unit |",
            "| --- | --- | --- |",
            *rows,
            "",
            "| Facility | Balance | Rate | Unit |",
            "| --- | --- | --- | --- |",
            *terms,
            "",
            "| Undrawn commitment | Unit |",
            "| --- | --- |",
            "| 163 | USD millions |",
            "| 843 | USD millions |",
            "",
        ]
    )


def test_ak29_retained_answer_with_treatment_and_undrawn_gives_the_spec_figures() -> None:
    """The retained answer's forecast inputs block, read from the fixture and changed only by:
    `treatment` "refinanced" on every facility except two; "Receivables facility" `treatment`
    "repaid" (maturity 2025-07-11 as written) and `undrawn` "163"; "Revolving facility"
    `treatment` "refinanced" (maturity 2029-02-27, beyond the horizon) and `undrawn` "843".
    Expected: FY2025 REFERENCE closing debt 24,306 (exact); FY2027 DOWNSIDE closing cash 3,042
    and FY2025 DOWNSIDE gross leverage 7.38x (the spec's 7.53x year), each within one unit of
    its last stated place; undrawn 843 in
    FY2025 to FY2027 (1,006 less 163), and 1,006 in none of them."""
    text = AK29_FIXTURE.read_text(encoding="utf-8")
    marker = "### Forecast inputs (machine-readable)"
    head, _, tail = text.partition(marker)
    assert head and tail
    fence = tail.split("```json\n", 1)[1].split("\n```", 1)[0]
    inputs = json.loads(fence)
    for facility in inputs["facilities"]:
        facility["treatment"] = "refinanced"
        if facility["name"] == "Receivables facility":
            facility["treatment"] = "repaid"
            facility["undrawn"] = "163"
        if facility["name"] == "Revolving facility":
            facility["undrawn"] = "843"
    block = f"{marker}\n\n```json\n{json.dumps(inputs)}\n```\n"
    cp1 = _ak29_cp1(inputs["facilities"])
    exact = json.loads(
        cpos_forecast.model_files(cp1.encode(), block.encode())["forecast_exact.json"]
    )
    reference = {y["year"]: y for y in exact["outputs"]["REFERENCE"]["years"]}
    downside = {y["year"]: y for y in exact["outputs"]["DOWNSIDE"]["years"]}
    assert Decimal(reference[2025]["closing_debt"]["amount"]) == Decimal(24306)
    assert abs(Decimal(downside[2027]["closing_cash"]["amount"]) - Decimal(3042)) <= 1
    leverage = Decimal(downside[2025]["total_leverage"]["amount"])
    assert abs(leverage - Decimal("7.38")) <= Decimal("0.01")
    for year in (2025, 2026, 2027):
        assert Decimal(reference[year]["undrawn"]["amount"]) == Decimal(843), year
