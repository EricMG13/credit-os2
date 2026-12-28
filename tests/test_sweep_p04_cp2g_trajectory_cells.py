"""CP-2G T2H.8 trajectory cells and the T2H.2 supported-EBITDA adjustment, hand-computed."""

from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from deploy_workflow.owners import cp2g as g
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as BASIS

V = lambda x: g.Val(D(x))
MISSING = SimpleNamespace(status="missing", amount=None)


def _run(leverage: tuple[str, str, str], tl0: str = "4.0") -> SimpleNamespace:
    years = tuple(SimpleNamespace(total_leverage=V(x), ebitda=V(330)) for x in leverage)
    case = SimpleNamespace(years=years)
    return SimpleNamespace(
        basis=BASIS, tl0=V(tl0), supported=V("300"), path={"base": case, "down": case}
    )


def _cells(run: SimpleNamespace) -> dict[str, g.Fact]:
    book = g._Book(BASIS)
    g._t2h8(book, run)  # type: ignore[arg-type]
    return {k: c.fact for k, c in book.by_id.items()}


@pytest.mark.parametrize(
    ("leverage", "word", "change", "peak", "peak_year"),
    [
        (("3.5", "4.5", "3.0"), "Deleveraging", "-1.0", "4.5", "FY2027"),  # 3.0 - 4.0
        (("3.5", "4.5", "5.0"), "Releveraging", "1.0", "5.0", "FY2028"),  # 5.0 - 4.0
        (("4.2", "3.0", "4.0"), "Flat", "0.0", "4.2", "FY2026"),  # change exactly zero
    ],
)
def test_t2h8_cells(
    leverage: tuple[str, str, str], word: str, change: str, peak: str, peak_year: str
) -> None:
    cells = _cells(_run(leverage))
    assert cells["T2H.8.base.trajectory"].text == word
    assert cells["T2H.8.base.change_vs_fy25"].amount == D(change)
    assert cells["T2H.8.base.peak_total_leverage"].amount == D(peak)
    assert cells["T2H.8.base.peak_period"].text == peak_year
    assert cells["T2H.8.base.total_leverage_fy28"].amount == D(leverage[2])


def test_t2h8_first_year_ebitda_is_forecast_less_supported() -> None:
    """330 forecast less 300 supported = +30."""
    cells = _cells(_run(("3.5", "4.5", "3.0")))
    assert cells["T2H.8.base.ebitda_fy26_vs_supported"].amount == D(30)


def test_t2h2_adjustment_is_supported_less_cp1_ebitda() -> None:
    """Supported 300 less CP-1 EBITDA 250 = +50."""
    ops = g.Operands(
        revenue=V(1), ebitda=V("250"), interest=V(1), taxes=V(1), wc=V(1), capex=V(1), fcf=V(1),
        debt=V("1000"), cash=V(1), undrawn=V(1),
    )  # fmt: skip
    run = SimpleNamespace(
        ops=ops, basis=BASIS, supported=V("300"), a25_fcf=V(1), tl0=V("4"), cp1d=None,
        cp1d_why="no CP-1D", cp1={k: MISSING for k in g.CP1_METRICS},
    )  # fmt: skip
    book = g._Book(BASIS)
    g._t2h2(book, run)  # type: ignore[arg-type]
    assert book.by_id["T2H.2.ebitda_adjustment.value"].fact.amount == D(50)


def test_leverage_claim_names_which_of_peak_and_final_year_is_not_calculated() -> None:
    p, f = "[P]", "[F]"
    assert g._leverage_claim("Base", p, f, (True, False), "FY2027") == (
        "In the Base case, total leverage peaks at [P] in FY2027; FY2028 leverage is not "
        "calculated: [F]."
    )
    assert g._leverage_claim("Base", p, f, (False, True), None) == (
        "In the Base case, total leverage ends FY2028 at [F]; the peak is not calculated: [P]."
    )


@pytest.mark.parametrize(
    ("min_liq", "limitation"), [(None, "Minimum liquidity was not assessed."), (D(100), None)]
)
def test_minimum_liquidity_claim_limitation_only_when_not_assessed(
    min_liq: D | None, limitation: str | None
) -> None:
    driver = SimpleNamespace(rationale="r", limitation=None)
    sub = SimpleNamespace(
        base_drivers=SimpleNamespace(**dict.fromkeys(g.DRIVERS, driver)),
        downside=SimpleNamespace(rationale="r", limitation=None),
        minimum_liquidity=SimpleNamespace(rationale="r"),
        assessment=SimpleNamespace(rationale="r", limitation=None),
    )
    run = SimpleNamespace(
        sub=sub,
        bound={},
        basis=BASIS,
        min_liq=min_liq,
        ctx=SimpleNamespace(cp1d=SimpleNamespace(state="absent")),
    )
    book = SimpleNamespace(status=lambda fid: "missing")
    results = {c: () for c in g.CASES}
    traj = {c: g.Trajectory(None, None, None) for c in g.CASES}
    claims = g._claims(book, run, (), results, traj)  # type: ignore[arg-type]
    (claim,) = [c for c in claims if c.claim_id == "T2H.3.minimum_liquidity"]
    assert claim.limitation == limitation
