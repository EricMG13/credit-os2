"""The Downside stress case follows the forward credit model (ruling 2026-11-13).

The fixture is cut verbatim from the real run tdg-full-copilot-sol-high-001-resume; the answer
keys below are hand-written from that run's own CP-2G figures (CP-2G.md C05) and CP-2A's s01.
"""

import hashlib
import json
import logging
import re
import types
from decimal import ROUND_HALF_EVEN, Context, Decimal, Inexact, localcontext
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.credit_os import store
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_forecast import model_files

FIXTURE = Path(__file__).parent / "fixtures" / "tdg_sol_high_2026_11_13"
CP1 = (FIXTURE / "CP-1-tables.md").read_bytes()
BLOCK = (FIXTURE / "CP-2G-forecast-block.md").read_text(encoding="utf-8")
T2DS = (FIXTURE / "CP-2A-T2DS.1.md").read_bytes()
FENCED = re.compile(r"```json\n(.*?)\n```", re.DOTALL)


def block_with(**changes) -> str:
    """The real block with some keys replaced (nothing else edited)."""
    match = FENCED.search(BLOCK)
    document = json.loads(match.group(1))
    document.update(changes)
    return BLOCK[: match.start(1)] + json.dumps(document) + BLOCK[match.end(1) :]


def shock(decline="0.2", increase="0.3"):
    return {"ebitda_decline": decline, "rate_increase": increase}


def exact_of(block: str) -> dict:
    return json.loads(model_files(CP1, block.encode())["forecast_exact.json"])


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# --- 1. the calculation ---------------------------------------------------------------------


def test_the_stress_case_is_the_shock_on_the_downside_drivers_for_the_real_run():
    exact = exact_of(block_with(downside_shock=shock()))
    years = exact["outputs"]["DOWNSIDE"]["years"]
    assert [y["revenue"]["amount"] for y in years] == ["7940", "7940", "7940"]  # flat, not +12%
    first = years[0]
    assert Decimal(first["ebitda"]["amount"]) == Decimal("3338.6112")  # 7940 x 0.5256 x 0.8
    # The module printed 1982.936 (CP-2G.md C05) because it rounded its shocked yield to 0.0797.
    # The proportional field gives the exact figure 24880 x 0.0613 x 1.3 = 1982.6872; the 0.2488
    # difference is that rounding, and no tolerance is used to make them equal.
    assert Decimal(first["interest"]["amount"]) == Decimal("1982.68720")
    coverage = Decimal(first["ebitda"]["amount"]) / Decimal(first["interest"]["amount"])
    assert coverage.quantize(Decimal("0.01")) == Decimal("1.68")  # the module's own figure
    assert exact["downside_basis"] == "downside_drivers"


def test_without_downside_drivers_the_shock_is_on_the_base_drivers_and_the_bytes_are_unchanged():
    files = model_files(CP1, block_with(downside_drivers=None).encode())
    exact = json.loads(files["forecast_exact.json"])
    assert "downside_basis" not in exact
    revenue = exact["outputs"]["DOWNSIDE"]["years"][0]["revenue"]["amount"]
    assert Decimal(revenue) == Decimal("8892.8")  # 7940 x 1.12, base growth
    # Pinned from origin/main's output for the same block before the change. T16 reworded the
    # published limit sentence, which changes these two files only; with the earlier sentence put
    # back they digest to the pins before it:
    #   forecast_exact.json 01595b50efc9e010dacc47aa01ea2b052c5a2b4f22a0d7215079b8530e7177d7
    #   calculation.json    e2c2cd687f2b3c7a6f423beba59543b4dd0d16e1af5964ea3fa04312ce1d2682
    assert sha(files["forecast_exact.json"]) == (
        "e2c2f5854674b6d9143037789cab5f62e3c3477cfe43818c7e9c6dc67807a251"
    )
    assert sha(files["calculation.json"]) == (
        "a5705094b963f6992eb22012532076d5733db11389b308af781627495c7c932f"
    )


def test_a_block_with_no_shock_publishes_the_bytes_it_always_did():
    files = model_files(CP1, block_with(downside_shock=None).encode())
    assert "downside_basis" not in json.loads(files["forecast_exact.json"])
    # T16 reworded the published limit sentence, which changes these two files only; with the
    # earlier sentence put back they digest to the pins before it:
    #   forecast_exact.json 80ca308273bf8baf666c63f0c82e2e74fee70a2a13befe627c64ca0a8394a5d1
    #   calculation.json    177de2661617322811f741e16b764dc13e70a572374adcc05094f483dba904bc
    assert sha(files["forecast_exact.json"]) == (
        "c844816b9f61932044b6b2229fe9d138447e1bdbe959241e77a8949c4d51174a"
    )
    assert sha(files["calculation.json"]) == (
        "3086e2265f3d133c45e599ac911572b37a9250fe950158445a39750c5322399a"
    )


decimals = st.integers(min_value=0, max_value=10_000).map(lambda n: str(Decimal(n) / 10_000))


def _format_exact(value: Decimal) -> str:
    if value == 0:
        return "0"
    with localcontext() as ctx:
        ctx.prec = 80
        return format(value.normalize(), "f")


def _independent_downside_reference(
    document: dict, decline: str, increase: str
) -> list[dict[str, str | None]]:
    """Pure-Decimal 3-year accounting oracle independent of `cp2g` and `cpos_forecast`."""
    base = document["base"]
    base_drivers = document["base_drivers"]
    override = document.get("downside_drivers") or {}
    drivers = {name: override.get(name, base_drivers[name])["values"] for name in base_drivers}
    revenue = Decimal(base["revenue"]["amount"])
    debt = Decimal(base["debt"]["amount"])
    cash = Decimal(base["cash"]["amount"])
    s = Decimal(decline)
    k = Decimal(increase)
    exact_ctx = Context(prec=38, rounding=ROUND_HALF_EVEN)
    exact_ctx.traps[Inexact] = True
    ratio_ctx = Context(prec=38, rounding=ROUND_HALF_EVEN)
    years: list[dict[str, str | None]] = []
    for t in range(3):
        with localcontext(exact_ctx):
            g = Decimal(drivers["revenue_growth"][t])
            m = Decimal(drivers["ebitda_margin"][t])
            c = Decimal(drivers["capex_pct_revenue"][t])
            w = Decimal(drivers["tax_wc_pct_revenue"][t])
            r = Decimal(drivers["interest_rate"][t])
            div = Decimal(drivers["dividends"][t])
            rep = Decimal(drivers["debt_repayment"][t])
            revenue = revenue * (Decimal(1) + g)
            ebitda = revenue * m * (Decimal(1) - s)
            interest = debt * (r * (Decimal(1) + k))
            tax_wc = revenue * w
            capex = revenue * c
            fcf = (ebitda - interest - tax_wc) - capex
            debt = debt - rep
            cash = cash + fcf - div - rep
        if interest <= 0:
            coverage_text: str | None = None
        else:
            with localcontext(ratio_ctx):
                coverage_text = _format_exact(ebitda / interest)
        years.append(
            {
                "revenue": _format_exact(revenue),
                "ebitda": _format_exact(ebitda),
                "interest": _format_exact(interest),
                "closing_cash": _format_exact(cash),
                "coverage": coverage_text,
            }
        )
    return years


@settings(max_examples=25, deadline=None)
@given(
    decline=decimals,
    increase=decimals,
    growth=st.lists(decimals, min_size=3, max_size=3),
    with_downside_drivers=st.booleans(),
)
def test_the_stress_case_equals_the_forecast_of_the_shock_over_the_cases_drivers(
    decline, increase, growth, with_downside_drivers
):
    downside = None
    if with_downside_drivers:
        driver = {
            "values": growth,
            "category": "Analyst Interpretation",
            "rationale": "r",
            "limitation": None,
        }
        downside = {"revenue_growth": driver}
    block = block_with(downside_shock=shock(decline, increase), downside_drivers=downside)
    document = json.loads(FENCED.search(block).group(1))
    expected_years = _independent_downside_reference(document, decline, increase)
    exact = exact_of(block)
    got = exact["outputs"]["DOWNSIDE"]["years"]
    for year, want in zip(got, expected_years, strict=True):
        for name in ("revenue", "ebitda", "interest", "closing_cash", "coverage"):
            assert year[name]["amount"] == want[name]
    assert ("downside_basis" in exact) is with_downside_drivers
    if with_downside_drivers:
        assert exact["downside_basis"] == "downside_drivers"


def test_downside_stress_three_year_literal_answer_key():
    downside = {
        "revenue_growth": {
            "values": ["0", "0", "0"],
            "category": "Analyst Interpretation",
            "rationale": "r",
            "limitation": None,
        }
    }
    exact = exact_of(block_with(downside_shock=shock("0.2", "0.3"), downside_drivers=downside))
    assert exact["downside_basis"] == "downside_drivers"
    got = exact["outputs"]["DOWNSIDE"]["years"]
    literal_expected = [
        {
            "revenue": "7940",
            "ebitda": "3338.6112",
            "interest": "1982.6872",
            "closing_cash": "1553.504",
            "coverage": "1.6838819557618569384015794321968689766",
        },
        {
            "revenue": "7940",
            "ebitda": "3338.6112",
            "interest": "1936.467",
            "closing_cash": "-309.7718",
            "coverage": "1.7240733769281893262317405873686460962",
        },
        {
            "revenue": "7940",
            "ebitda": "3338.6112",
            "interest": "1929.13552",
            "closing_cash": "-2165.71612",
            "coverage": "1.7306255394644332711265406589994258154",
        },
    ]
    for year, want in zip(got, literal_expected, strict=True):
        for name, value in want.items():
            assert year[name]["amount"] == value


# --- 2. the page's labels -------------------------------------------------------------------

BASIS_LABEL = "Downside stress (shock on downside drivers)"
BASIS_NOTE = (
    "Downside case is the stress case: a shock applied to the model's own downside drivers."
)
OLD_LABEL = "Downside stress (shock on base drivers)"
OLD_NOTE = "Downside case is the stress case: a shock applied to the base-case drivers."


def test_the_page_names_the_basis_the_model_states():
    exact = {
        "outputs": {
            k: {"years": [{"year": 2025, "planning_start": "a", "planning_end": "b"}]}
            for k in ("REFERENCE", "DOWNSIDE_DRIVERS", "DOWNSIDE")
        },
        "scope_limits": [],
        "downside_basis": "downside_drivers",
    }
    cases, _, keys = store.forecast_inputs(exact)
    assert dict(zip(keys, (name for name, _ in cases), strict=True))["DOWNSIDE"] == BASIS_LABEL
    assert store.main_cases(cases, keys)[2] == BASIS_NOTE
    older = {k: v for k, v in exact.items() if k != "downside_basis"}
    cases, _, keys = store.forecast_inputs(older)
    assert dict(zip(keys, (name for name, _ in cases), strict=True))["DOWNSIDE"] == OLD_LABEL
    assert store.main_cases(cases, keys)[2] == OLD_NOTE


# --- 3. the instruction ---------------------------------------------------------------------


def test_the_instruction_says_the_shock_is_one_cp2a_row_and_a_proportional_interest_increase():
    text = cpos_launch.FORECAST_BLOCK
    assert "applies it to the base drivers." not in text
    assert "`ebitda_decline` is copied from CP-2A's Downside row." in text
    assert "proportional cash-interest increase, never a yield change" in text
    assert (
        "The shock is applied to your downside drivers, or to the base drivers when you set none."
        in text
    )


# --- 4. the launcher's check ----------------------------------------------------------------

# The real form: a blank line between the marker and the table.
SOL_001_T2DS = (FIXTURE / "CP-2A-T2DS.1-sol-001.md").read_bytes()


def task_with(cp2a: bytes | None):
    handoffs = {"CP-1": CP1}
    if cp2a is not None:
        handoffs["CP-2A"] = cp2a
    return types.SimpleNamespace(module_id="CP-2G", handoffs=handoffs)


def issues(block, cp2a):
    return cpos_launch._forecast_issues(task_with(cp2a), block)


def test_the_module_as_sent_is_sent_back_because_a_yield_change_is_not_a_scenario():
    (issue,) = issues(BLOCK, T2DS)  # 0.2 / 0.0184, as the module sent it
    assert "copy one CP-2A scenario" in issue
    assert "never a yield change" in issue
    assert "0.2000 / 0.3000" in issue and "0.4000 / 0.3000" in issue


def test_the_stated_scenario_is_accepted_whatever_its_trailing_zeros():
    assert issues(block_with(downside_shock=shock("0.2", "0.3")), T2DS) == ()
    assert issues(block_with(downside_shock=shock("0.4000", "0.30")), T2DS) == ()


@pytest.mark.parametrize(
    "cp2a",
    [
        None,
        b"No tables here.\n",
        b"<!-- table-id: T2DS.1 -->\n| Scenario | Name |\n|---|---|\n| s01 | x |\n",
        (
            b"<!-- table-id: T2DS.1 -->\n| Scenario | EBITDA decline | Cash-interest increase |\n"
            b"|---|---|---|\n| s01 | n/a | n/a |\n"
        ),
    ],
    ids=["no CP-2A", "no table", "no columns", "no row readable"],
)
def test_a_table_python_cannot_read_never_sends_the_block_back(cp2a):
    assert issues(BLOCK, cp2a) == ()  # documented fail-open: a repair round costs money


def test_no_shock_needs_no_scenario():
    assert issues(block_with(downside_shock=None), T2DS) == ()


def table(*rows: str, header="EBITDA decline s | Cash-interest increase k", blank="") -> bytes:
    columns = header.count("|") + 2
    text = f"<!-- table-id: T2DS.1 -->\n{blank}| Scenario | {header} |\n|{'---|' * columns}\n"
    return (text + "".join(f"| {row} |\n" for row in rows)).encode()


CORRECT = block_with(downside_shock=shock("0.2", "0.3"))

READABLE_FORMS = {
    "percent only": table("s00 | 0% | 0%", "s01 | 20% | 30%"),
    "bare percent numbers": table(
        "s00 | 0 | 0", "s01 | 20 | 30", header="EBITDA decline (%) | Cash-interest increase (%)"
    ),
    "percent then fraction": table("s00 | 0 | 0", "s01 | 20% (0.2000) | 30% (0.3000)"),
    "five decimals": table("s00 | 0 | 0", "s01 | 0.2000 | 0.31606"),
    "above one": table("s00 | 0 | 0", "s01 | 0.2000 | 1.5000 fraction; 150%"),
    "anchor column first": table(
        "s01 | 0.2000 | 0.3160621762 anchor | 0.3000",
        header="EBITDA decline s | Interest increase anchor | Cash-interest increase k",
    ),
    "narrative header": table(
        "s01 | two shocks | 0.2000 | 0.3000",
        header="Why: EBITDA decline with interest increase | EBITDA decline s | Cash-interest "
        "increase k",
    ),
    "bold": table("s00 | 0 | 0", "s01 | **0.20** | **0.30**"),
    "signed": table("s00 | 0 | 0", "s01 | 0.20 | +0.30 (+30%)", "s02 | 0.40 | +0.30 (+30%)"),
    "control only": table("s00 | 0 | 0", "s01 | 20% | 30%"),
}


@pytest.mark.parametrize("cp2a", READABLE_FORMS.values(), ids=READABLE_FORMS.keys())
def test_a_table_that_is_not_wholly_read_never_sends_back_a_correct_block(cp2a):
    assert issues(CORRECT, cp2a) == ()
    assert issues(block_with(downside_shock=shock("0", "0")), cp2a) == ()


def test_the_real_sol_001_table_with_its_blank_line_is_read():
    assert issues(block_with(downside_shock=shock("0.20", "0.025")), SOL_001_T2DS) == ()
    (issue,) = issues(block_with(downside_shock=shock("0.2", "0.0015")), SOL_001_T2DS)
    assert "0.20 / 0.025" in issue
    assert issues(block_with(downside_shock=shock("0.75", "0.10")), SOL_001_T2DS) == ()


def test_the_real_sol_high_table_accepts_its_rows_and_rejects_the_yield_change():
    assert len(issues(BLOCK, T2DS)) == 1  # 0.2 / 0.0184
    assert issues(CORRECT, T2DS) == ()
    assert issues(block_with(downside_shock=shock("0.4", "0.3")), T2DS) == ()


def test_the_issue_names_the_null_way_out():
    (issue,) = issues(BLOCK, T2DS)
    assert "set `downside_shock` to null" in issue
    assert "null when no shock was supplied" in cpos_launch.FORECAST_BLOCK


def test_at_most_eight_pairs_are_listed():
    rows = [f"s{n:02d} | 0.{n:02d} | 0.0{n % 10}" for n in range(1, 21)]
    (issue,) = issues(BLOCK, table(*rows))
    assert issue.count(" / 0.0") == 8 + 1  # eight listed pairs and the block's own
    assert "and 12 more" in issue


def test_a_skipped_check_is_logged_with_its_reason(caplog):
    assert issues(CORRECT, READABLE_FORMS["percent only"]) == ()
    # The T2H.6 downside check (f68456d6) logs its own skip for this block, which has no T2H.6.
    (record,) = [r for r in caplog.records if "downside_shock" in r.msg]
    assert (record.levelno, "not checked against downside_shock" in record.msg) == (30, True)
    assert "does not open with a Share" in record.getMessage()


def sent_back_for(cp2a: str) -> tuple[str, ...]:
    return issues(block_with(downside_shock=shock("0.4", "0.3")), cp2a.encode())


@pytest.mark.parametrize(
    "cell",
    ["1) 0.20", "1 − 0.80 = 0.20", "0,20", "0 → 0.20", "0 (fixed-rate debt); 0.30 on floating"],
)
def test_a_cell_whose_text_after_its_share_adds_a_number_fails_open(cell):
    text = T2DS_HEAD + DIV + S00 + f"| s01 | {cell} | 0.30 |\n" + S02
    assert issues(CORRECT, text.encode()) == ()


@pytest.mark.parametrize(
    ("cell", "share"), [("0.2000 fraction; 20%", "0.2000"), ("0.025 (2.5% increase)", "0.025")]
)
def test_a_share_with_only_the_percent_that_restates_it_is_read(cell, share):
    rows = f"| s00 | 0 | 0 |\n| s01 | {cell} | {cell} |\n"
    assert cpos_launch._cp2a_scenarios(T2DS_HEAD + DIV + rows) == (("0", "0"), (share, share))


T2DS_HEAD = "<!-- table-id: T2DS.1 -->\n| Scenario | EBITDA decline | Interest increase |\n"
DIV = "|---|---|---|\n"
S00, S01, S02 = "| s00 | 0 | 0 |\n", "| s01 | 0.20 | 0.30 |\n", "| s02 | 0.40 | 0.30 |\n"


@pytest.mark.parametrize(
    "text",
    [
        T2DS_HEAD + S02 + S01,
        T2DS_HEAD + DIV + S00 + S01 + "s02 | 0.40 | 0.30 |\n",
        T2DS_HEAD + DIV + S00 + S01 + "  " + S02,
        T2DS_HEAD + DIV + S00 + S01 + "| s02 adverse \\| 1 notch | 0.40 | 0.30 |\n",
        T2DS_HEAD + DIV + S00 + S01 + "\n" + S02,
    ],
    ids=["no divider", "no leading pipe", "indented", "escaped pipe", "blank"],
)
def test_a_table_that_may_not_end_where_python_stopped_fails_open(text):
    assert sent_back_for(text) == ()


def test_the_logged_row_is_cut_to_two_hundred_characters(caplog):
    with caplog.at_level(logging.INFO, logger=cpos_launch.__name__):
        sent_back_for(T2DS_HEAD + DIV + S00 + "| s01 | x" + "y" * 5000 + " | 0.30 |\n")
    assert max(len(r.getMessage()) for r in caplog.records) < 400


def test_a_table_of_control_rows_only_fails_open():
    assert issues(CORRECT, table("s00 | 0 | 0", "s00b | 0.0000 | 0")) == ()


def test_one_header_cell_naming_both_columns_fails_open():
    text = table("s00 | 0", "s01 | 0.20", header="EBITDA decline and interest increase")
    assert issues(CORRECT, text) == ()
