"""CP-3D deterministic math gate tests (`deploy_workflow.method_scripts_cp3d`).

SYNTHETIC: every handoff here is hand-made in the transport's layout (`##` sections, registers
as `###` headings with pipe tables). Every expected yield, accrued interest, spread and break-even
default rate is worked independently by hand or closed-form / independent bisection in comments and
test fixtures, never copied from the module under test.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow import method_scripts as ms
from deploy_workflow import method_scripts_cp3d as cp3d
from deploy_workflow.owners import cpos_launch
from tests.test_cpos_launch import INSTRUCTION_BUDGET, all_instructions, usd_only_examples

ROOT = Path(__file__).resolve().parents[1]


def _independent_semiannual_ytm(dirty_price: float, cashflows: list[tuple[float, float]]) -> float:
    """Independent floating-point bisection on (period_units, cf) for hand-worked verification."""
    lo, hi = -0.95, 10.0
    for _ in range(120):
        mid = (lo + hi) / 2.0
        pv = sum(cf / ((1.0 + mid / 2.0) ** w) for w, cf in cashflows)
        if pv > dirty_price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _handoff(
    *,
    conventions: str,
    t3e1_rows: list[str],
    t3e2_rows: list[str],
    t3e5_rows: list[str] | None = None,
    frontmatter: str = "module_id: CP-3D\n",
) -> str:
    parts = [
        "---",
        frontmatter.strip(),
        "---",
        "## Findings",
        "",
    ]
    if conventions:
        parts.extend(["### Convention lock", conventions, ""])
    parts.extend(
        [
            "### T3E.1 — Instrument and Market Source Register",
            (
                "| security_id | issuer | currency | coupon | maturity/call | seniority | source "
                "| timestamp | quote_type | freshness |"
            ),
            "|---|---|---|---|---|---|---|---|---|---|",
            *t3e1_rows,
            "",
            "### T3E.2 — Market Snapshot",
            (
                "| security_id | bid/mid/ask or evaluated price | yield | spread/OAS/DM "
                "| duration | benchmark | observation ID |"
            ),
            "|---|---|---|---|---|---|---|",
            *t3e2_rows,
            "",
        ]
    )
    if t3e5_rows is not None:
        parts.extend(
            [
                "### T3E.5 — Implied Risk Calculations",
                (
                    "| security_id | model | horizon | recovery | discount/benchmark "
                    "| implied default/loss/break-even | formula ID | limitation |"
                ),
                "|---|---|---|---|---|---|---|---|",
                *t3e5_rows,
                "",
            ]
        )
    parts.extend(["## Calculations", "", "## Gaps", ""])
    return "\n".join(parts)


def _by_figure(outcomes: tuple[ms.Outcome, ...] | list[ms.Outcome]) -> dict[str, ms.Outcome]:
    return {o.figure: o for o in outcomes}


# --- 1. Par bond via untouched bond_analytics.py ------------------------------------------------


def test_par_bond_act365f_verified_via_bond_analytics_script():
    """SYNTHETIC par bond: price 100.0, coupon 6.0%, 5.0y, benchmark 4.00%, recovery 40%,
    horizon 5.0y -> YTM = 6.00%, YTW = 6.00%, spread = (0.06 - 0.04) * 10000 = 200 bps,
    annual break-even = 0.02 / (1 - 0.40) = 1/30 = 3.3333% (3.33%),
    cumulative break-even = 1 - (29/30)^5 = 0.1558895... (15.59%).
    Must invoke archived bond_analytics.py `compute` directly.
    """
    doc = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| BOND-PAR | Alpha | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=[
            "| BOND-PAR | 100.00 | YTM 6.00% / YTW 6.00% | 200 bps | 4.21 | Bund 4.00% | OBS-1 |"
        ],
        t3e5_rows=[
            (
                "| BOND-PAR | Break-even default | 5.0y | 40% | Bund 4.00% "
                "| 3.33% annual / 15.59% cumulative | F-1 | Model-dependent |"
            )
        ],
    )

    loaded = ms._loaded(cp3d.BOND_ANALYTICS)
    original_compute = loaded.script.compute
    calls = 0

    def spy_compute(payload: dict[str, object]) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return original_compute(payload)

    with patch.object(loaded.script, "compute", side_effect=spy_compute):
        outcomes = ms.run("CP-3D", doc)

    assert calls == 1
    by_fig = _by_figure(outcomes)
    assert by_fig["YTM"].status == "agreed"
    assert by_fig["YTW"].status == "agreed"
    assert by_fig["Spread"].status == "agreed"
    assert by_fig["Break-even default (annual)"].status == "agreed"
    assert by_fig["Break-even default (cumulative)"].status == "agreed"
    assert ms.issues("CP-3D", doc) == ()


# --- 2. US HY 30/360 callable bond above call price (YTW = YTC < YTM) ---------------------------


def test_callable_hy_bond_30_360_ytw_catches_ytm_substitution():
    """SYNTHETIC US HY callable bond: coupon 8.0%, 30/360, semi-annual, settlement 2025-06-15,
    maturity 2030-06-15, call 2026-06-15 @ 102.0, clean price 105.00 (accrued = 0 on coupon date).
    Hand-worked YTC (2 periods: 4 at w=1, 106 at w=2):
      106*x^2 + 4*x - 105 = 0 -> x = (-4 + sqrt(16 + 4*106*105)) / 212 = 0.9765827455
      y_tc = 2 * (1/x - 1) = 0.04795754 -> 4.80%.
    Hand-worked YTM (10 periods: 4 for k=1..9, 104 at k=10):
      at 6.80% (1.034/period): 4*(1-1.034^-10)/0.034 + 100*1.034^-10 = 105.0032 -> 6.80%.
    """
    ytc_hand = 2.0 * ((212.0 / (-4.0 + (16.0 + 4.0 * 106.0 * 105.0) ** 0.5)) - 1.0)
    assert abs(ytc_hand - 0.04795754) < 1e-6
    ytm_hand = _independent_semiannual_ytm(
        105.0, [(float(i), 4.0 + (100.0 if i == 10 else 0.0)) for i in range(1, 11)]
    )
    assert abs(ytm_hand - 0.068006) < 1e-4

    conv = "Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15\nPrice basis: clean"
    t1_row = (
        "| HY-CALL | Beta | EUR | 8.0% | 2030-06-15; call 2026-06-15 @ 102.0 "
        "| Unsecured | TRACE | 2025-06-15 | mid | Fresh |"
    )
    good_doc = _handoff(
        conventions=conv,
        t3e1_rows=[t1_row],
        t3e2_rows=[
            "| HY-CALL | 105.00 | YTM 6.80% / YTW 4.80% | 180 bps | 0.96 | Bund 3.00% | OBS-2 |"
        ],
    )
    by_fig = _by_figure(ms.run("CP-3D", good_doc))
    assert by_fig["YTM"].status == "agreed"
    assert by_fig["YTW"].status == "agreed"
    assert by_fig["Spread"].status == "agreed"
    assert ms.issues("CP-3D", good_doc) == ()

    # Classic callable-bond bug: model reports YTM (6.80%) as the single yield / YTW.
    bad_doc = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[t1_row],
        t3e2_rows=["| HY-CALL | 105.00 | 6.80% | 380 bps | 3.80 | Bund 3.00% | OBS-2 |"],
    )
    bad_by_fig = _by_figure(ms.run("CP-3D", bad_doc))
    assert bad_by_fig["YTW"].status == "disagreed"
    assert bad_by_fig["Spread"].status == "disagreed"
    assert len(ms.issues("CP-3D", bad_doc)) == 2


# --- 3. Dated settlement mid-coupon with accrued interest (30/360) ------------------------------


def test_dated_settlement_mid_coupon_accrued_30_360():
    """SYNTHETIC dated mid-coupon 30/360 bond:
    coupon 6.0%, maturity 2030-06-15, settlement 2025-09-15, clean price 98.50.
    Under US 30/360:
      prev coupon 2025-06-15, next coupon 2025-12-15 -> 180/360 = 0.5 yr.
      2025-06-15 to 2025-09-15 = (3*30 + 0)/360 = 90/360 = 0.25 yr (half the period).
      accrued_interest = (6.0 / 2) * (0.25 / 0.5) = 1.50 exact.
      dirty_price = 98.50 + 1.50 = 100.00.
      w_k = 0.5, 1.5, ..., 9.5 (10 payments of 3.0 + 100.0 at k=10).
    """
    cfs, accrued = cp3d.dated_schedule(
        Decimal("6.0"),
        date(2030, 6, 15),
        date(2025, 9, 15),
        convention=cp3d.BondConvention("30/360", "semi-annual"),
    )
    assert accrued == Decimal("1.50")
    assert len(cfs) == 10
    assert cfs[0] == (Decimal("0.5"), Decimal("3.0"))
    assert cfs[-1] == (Decimal("9.5"), Decimal("103.0"))

    hand_ytm = _independent_semiannual_ytm(
        100.00, [(0.5 + i, 3.0 + (100.0 if i == 9 else 0.0)) for i in range(10)]
    )
    ytm_pct = f"{hand_ytm * 100:.2f}%"

    conv = "Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-09-15\nPrice basis: clean"
    t1_row = (
        "| BOND-MID | Gamma | GBP | 6.0% | 2030-06-15 "
        "| Senior | Dealer | 2025-09-15 | mid | Fresh |"
    )
    good = _handoff(
        conventions=conv,
        t3e1_rows=[t1_row],
        t3e2_rows=[f"| BOND-MID | 98.50 | {ytm_pct} | — | 4.1 | — | OBS-3 |"],
    )
    assert _by_figure(ms.run("CP-3D", good))["YTM"].status == "agreed"
    assert ms.issues("CP-3D", good) == ()

    # Stating unadjusted par yield 6.00% ignores the 1.50 accrued (dirty 100.00, short first stub)
    wrong = good.replace(ytm_pct, "6.00%")
    assert _by_figure(ms.run("CP-3D", wrong))["YTM"].status == "disagreed"
    assert len(ms.issues("CP-3D", wrong)) == 1


# --- 4. Distressed bond & extreme distressed break-even boundary --------------------------------


def test_distressed_and_extreme_distressed_breakeven_boundary():
    """SYNTHETIC distressed bond (price 45.0, 6.0%, 5.0y) and extreme distressed bond
    (price 20.0, 6.0%, 1.0y where implied annual break-even > 100%).
    """
    hand_ytm_4a = _independent_semiannual_ytm(
        45.0, [(float(i), 3.0 + (100.0 if i == 10 else 0.0)) for i in range(1, 11)]
    )
    spread_bps_4a = (hand_ytm_4a - 0.04) * 10000.0
    be_ann_4a = (spread_bps_4a / 10000.0) / 0.60
    be_cum_4a = 1.0 - (1.0 - be_ann_4a) ** 5.0

    doc_4a = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| DIST-1 | Delta | EUR | 6.0% | 5.0y | Senior | Quote | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=[
            (
                f"| DIST-1 | 45.00 | {hand_ytm_4a * 100:.2f}% | {spread_bps_4a:.0f} bps "
                "| 3.5 | 4.00% | OBS-4A |"
            )
        ],
        t3e5_rows=[
            (
                f"| DIST-1 | Break-even default | 5.0y | 40% | 4.00% | "
                f"{be_ann_4a * 100:.2f}% annual / {be_cum_4a * 100:.2f}% cumulative "
                "| F-4A | Distressed |"
            )
        ],
    )
    by_4a = _by_figure(ms.run("CP-3D", doc_4a))
    assert by_4a["YTM"].status == "agreed"
    assert by_4a["Spread"].status == "agreed"
    assert by_4a["Break-even default (annual)"].status == "agreed"
    assert by_4a["Break-even default (cumulative)"].status == "agreed"
    assert ms.issues("CP-3D", doc_4a) == ()

    # Extreme distressed: price 20.0, coupon 6.0%, 1.0y -> annual break-even > 1 -> Not Calculable
    hand_ytm_4b = _independent_semiannual_ytm(20.0, [(1.0, 3.0), (2.0, 103.0)])
    spread_bps_4b = (hand_ytm_4b - 0.04) * 10000.0
    assert (spread_bps_4b / 10000.0) / 0.60 > 1.0

    doc_4b_nc = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| DIST-EXT | Delta | EUR | 6.0% | 1.0y | Senior | Quote | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=[
            (
                f"| DIST-EXT | 20.00 | {hand_ytm_4b * 100:.2f}% | {spread_bps_4b:.0f} bps "
                "| 0.8 | 4.00% | OBS-4B |"
            )
        ],
        t3e5_rows=[
            (
                "| DIST-EXT | Break-even default | 1.0y | 40% | 4.00% "
                "| Not Calculable | F-4B | >100% annual |"
            )
        ],
    )
    by_4b = _by_figure(ms.run("CP-3D", doc_4b_nc))
    assert by_4b["YTM"].status == "agreed"
    assert by_4b["Break-even default"].status == "agreed"
    assert by_4b["Break-even default"].recomputed_label == "Not Calculable"
    assert ms.issues("CP-3D", doc_4b_nc) == ()

    # Claiming a numeric rate when probability model does not apply is disagreed
    doc_4b_bad = doc_4b_nc.replace("Not Calculable", "95.00% annual")
    by_4b_bad = _by_figure(ms.run("CP-3D", doc_4b_bad))
    assert by_4b_bad["Break-even default (annual)"].status == "disagreed"
    assert len(ms.issues("CP-3D", doc_4b_bad)) == 1


# --- 5. Negative-yield EUR benchmark & negative spread bond -------------------------------------


def test_negative_benchmark_and_negative_spread_bonds():
    """Case 5a: EUR benchmark -0.50%, bond yield +0.80% -> spread +130 bps.
    Case 5b: Premium bond yielding -0.25% vs benchmark +0.05% -> negative yield -0.25%,
    negative spread -30 bps; positive break-even default on negative spread rejected.
    """
    doc_5a = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| EUR-BOND | EuroCo | EUR | 0.80% | 5.0y | Senior | BVAL | 2021-06-15 | mid | Fresh |"
        ],
        t3e2_rows=["| EUR-BOND | 100.00 | 0.80% | +130 bps | 4.9 | Bund -0.50% | OBS-5A |"],
    )
    by_5a = _by_figure(ms.run("CP-3D", doc_5a))
    assert by_5a["YTM"].status == "agreed"
    assert by_5a["Spread"].status == "agreed"
    assert ms.issues("CP-3D", doc_5a) == ()

    # Case 5b: 0% coupon, 2.0y, 100 / (1 - 0.0025/2)^4 = 100.50156... -> y = -0.25%
    p_5b = 100.0 / ((1.0 - 0.0025 / 2.0) ** 4)
    doc_5b = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| NEG-YLD | PrimeCo | EUR | 0.00% | 2.0y | Senior | BVAL | 2021-06-15 | mid | Fresh |"
        ],
        t3e2_rows=[f"| NEG-YLD | {p_5b:.4f} | -0.25% | -30 bps | 2.0 | +0.05% | OBS-5B |"],
        t3e5_rows=[
            (
                "| NEG-YLD | Break-even default | 2.0y | 40% | +0.05% "
                "| Not Calculable | F-5B | Neg spread |"
            )
        ],
    )
    by_5b = _by_figure(ms.run("CP-3D", doc_5b))
    assert by_5b["YTM"].status == "agreed"
    assert by_5b["Spread"].status == "agreed"
    assert by_5b["Break-even default"].status == "agreed"
    assert ms.issues("CP-3D", doc_5b) == ()

    doc_5b_bad = doc_5b.replace("Not Calculable", "0.50% annual")
    by_5b_bad = _by_figure(ms.run("CP-3D", doc_5b_bad))
    assert by_5b_bad["Break-even default (annual)"].status == "disagreed"
    assert len(ms.issues("CP-3D", doc_5b_bad)) == 1


# --- 6. Deliberate 50 bps YTW error -------------------------------------------------------------


def test_deliberate_50bps_ytw_error_is_rejected():
    """Stating YTW off by +50 bps (+0.50%) on callable bond must disagree and enter ms.issues."""
    t1_row = (
        "| CALL-50 | Beta | EUR | 8.0% | 2030-06-15; call 2026-06-15 @ 102.0 "
        "| Senior | TRACE | 2025-06-15 | mid | Fresh |"
    )
    doc = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[t1_row],
        t3e2_rows=[
            # True YTW = 4.80%; stated 5.30% (+50 bps error)
            "| CALL-50 | 105.00 | YTM 6.80% / YTW 5.30% | 180 bps | 0.96 | Bund 3.00% | OBS-6 |"
        ],
    )
    by_fig = _by_figure(ms.run("CP-3D", doc))
    assert by_fig["YTM"].status == "agreed"
    assert by_fig["YTW"].status == "disagreed"
    issues = ms.issues("CP-3D", doc)
    assert len(issues) == 1
    assert "YTW" in issues[0]


# --- 7. Unstated conventions, unstated recovery, missing price, blocked -> explicit not checked ---


def test_unstated_conventions_recovery_price_and_blocked_never_default():
    """Missing day_count, missing compounding, missing recovery, missing price, and Blocked
    handoffs MUST emit explicit `not checked` (never silently default to 40% or ACT/365F).
    """
    no_dc = _handoff(
        conventions="Compounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS |"],
    )
    out_dc = ms.run("CP-3D", no_dc)
    assert out_dc and all(o.status == "not checked" for o in out_dc)
    assert "day_count" in out_dc[0].reason
    assert ms.issues("CP-3D", no_dc) == ()

    bad_dc = no_dc.replace(
        "Compounding: semi-annual", "Day count: ACT/360\nCompounding: semi-annual"
    )
    out_bad_dc = ms.run("CP-3D", bad_dc)
    assert out_bad_dc and out_bad_dc[0].status == "not checked"
    assert "ACT/360" in out_bad_dc[0].reason
    assert ms.issues("CP-3D", bad_dc) == ()

    no_rec = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS |"],
        t3e5_rows=[
            (
                "| B1 | Break-even default | 5.0y | [Insufficient Information] "
                "| 4.00% | 3.33% | F | G |"
            )
        ],
    )
    by_no_rec = _by_figure(ms.run("CP-3D", no_rec))
    assert by_no_rec["YTM"].status == "agreed"
    assert by_no_rec["Break-even default"].status == "not checked"
    assert "recovery" in by_no_rec["Break-even default"].reason.casefold()
    assert ms.issues("CP-3D", no_rec) == ()

    no_price = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | Not supplied: no dealer quote | 6.00% | 200 bps | 4.2 | 4.00% | OBS |"],
    )
    out_no_price = ms.run("CP-3D", no_price)
    assert out_no_price and all(o.status == "not checked" for o in out_no_price)
    assert ms.issues("CP-3D", no_price) == ()

    blocked_doc = "---\nmodule_id: CP-3D\nmodule_status: Blocked\n---\n\n## Gaps\nNo quotes.\n"
    out_blocked = ms.run("CP-3D", blocked_doc)
    assert len(out_blocked) == 1
    assert out_blocked[0].status == "not checked"
    assert "stopped at its gate" in out_blocked[0].reason
    assert ms.issues("CP-3D", blocked_doc) == ()


def test_additional_parsing_variants_and_fail_closed_checks():
    """Bid/mid/ask triple, bid/ask pair, % of par, annual compounding, dirty price, OAS,
    missing horizon, missing compounding, missing settlement, and unparseable call leg.
    """
    doc_annual = _handoff(
        conventions="Day count: 30/360\nCompounding: annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| ANN-1 | Co | EUR | 5.0% | 3.0y | Senior | BVAL | 2025-06-15 | bid/mid/ask | Fresh |"
        ],
        t3e2_rows=["| ANN-1 | 99.50 / 100.00 / 100.50 | 5.00% | 150 bps | 2.7 | 3.50% | OBS-A |"],
    )
    by_ann = _by_figure(ms.run("CP-3D", doc_annual))
    assert by_ann["YTM"].status == "agreed"
    assert by_ann["Spread"].status == "agreed"

    doc_pair = doc_annual.replace("99.50 / 100.00 / 100.50", "99.00 / 101.00")
    assert _by_figure(ms.run("CP-3D", doc_pair))["YTM"].status == "agreed"
    doc_pct_par = doc_annual.replace("99.50 / 100.00 / 100.50", "100.00% of par")
    assert _by_figure(ms.run("CP-3D", doc_pct_par))["YTM"].status == "agreed"

    hand_ytm_mid = _independent_semiannual_ytm(
        100.00, [(0.5 + i, 3.0 + (100.0 if i == 9 else 0.0)) for i in range(10)]
    )
    conv_dirty = (
        "Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-09-15\nPrice basis: dirty"
    )
    doc_dirty = _handoff(
        conventions=conv_dirty,
        t3e1_rows=[
            (
                "| DIRTY-1 | Gamma | GBP | 6.0% | 2030-06-15 "
                "| Senior | Dealer | 2025-09-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=[f"| DIRTY-1 | 100.00 | {hand_ytm_mid * 100:.2f}% | — | 4.1 | — | OBS-D |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_dirty))["YTM"].status == "agreed"

    doc_oas = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| OAS-1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| OAS-1 | 100.00 | 6.00% | OAS 195 bps | 4.2 | — | OBS-OAS |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_oas))["Spread"].status == "not checked"

    doc_no_h = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| NOH-1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| NOH-1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS-H |"],
        t3e5_rows=[
            (
                "| NOH-1 | Break-even default | [Insufficient Information] | 40% | 4.00% "
                "| 3.33% annual / 15.59% cumulative | F-H | Missing horizon |"
            )
        ],
    )
    by_noh = _by_figure(ms.run("CP-3D", doc_no_h))
    assert by_noh["Break-even default (annual)"].status == "agreed"
    assert by_noh["Break-even default (cumulative)"].status == "not checked"
    assert "horizon" in by_noh["Break-even default (cumulative)"].reason.casefold()

    doc_no_comp = doc_annual.replace("Compounding: annual\n", "")
    assert all(o.status == "not checked" for o in ms.run("CP-3D", doc_no_comp))
    doc_no_settle = doc_dirty.replace("\nSettlement: 2025-09-15", "")
    out_ns = ms.run("CP-3D", doc_no_settle)
    assert (
        out_ns and out_ns[0].status == "not checked" and "settlement" in out_ns[0].reason.casefold()
    )

    t1_bad_call = (
        "| CALL-GAP | Co | EUR | 8.0% | 2030-06-15 (callable) "
        "| Senior | TRACE | 2025-06-15 | mid | Fresh |"
    )
    doc_bad_call = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[t1_bad_call],
        t3e2_rows=["| CALL-GAP | 105.00 | YTW 4.80% | 180 bps | 1.0 | 3.00% | OBS-CG |"],
    )
    by_bad_call = _by_figure(ms.run("CP-3D", doc_bad_call))
    assert by_bad_call["YTW"].status == "not checked"
    assert by_bad_call["Spread"].status == "not checked"
    assert ms.issues("CP-3D", doc_bad_call) == ()


# --- 8. Integration & wiring tests --------------------------------------------------------------


def test_cp3d_registration_importlinter_and_prompt_budgets(tmp_path):
    assert "CP-3D" in ms.CHECKS
    assert "CP-3D" in ms.NOTES
    assert ms.CHECKS["CP-3D"][0].endswith("bond_analytics.py")
    assert usd_only_examples(ms.NOTES["CP-3D"]) == []

    for pathway in ("relative_value", "deep_credit_assessment"):
        sub = tmp_path / pathway
        sub.mkdir()
        _, texts = all_instructions(sub, pathway)
        head = texts["CP-3D"].partition(cpos_launch.METHOD_MARK)[0]
        assert head.count(ms.NOTES["CP-3D"]) == 1
        total = sum(len(t) for m, t in texts.items() if m != "CP-8")
        assert total <= INSTRUCTION_BUDGET[pathway]

    importlinter = (ROOT / ".importlinter").read_text(encoding="utf-8")
    assert "method_scripts_cp3d" in importlinter


# --- 9. Hypothesis property tests ---------------------------------------------------------------


@settings(max_examples=50, deadline=None)
@given(
    coupon=st.decimals(min_value=Decimal(0), max_value=Decimal(20), places=2),
    years=st.integers(min_value=1, max_value=10),
    p_low=st.decimals(min_value=Decimal(25), max_value=Decimal(140), places=2),
    delta=st.decimals(min_value=Decimal("0.10"), max_value=Decimal(20), places=2),
)
def test_property_price_yield_inverse_monotonicity(
    coupon: Decimal, years: int, p_low: Decimal, delta: Decimal
) -> None:
    p_high = p_low + delta
    conv = cp3d.BondConvention("30/360", "semi-annual")
    r_low = cp3d.compute_bond_analytics(
        cp3d.BondSpec(price=p_low, coupon=coupon, convention=conv, years_to_maturity=Decimal(years))
    )
    r_high = cp3d.compute_bond_analytics(
        cp3d.BondSpec(
            price=p_high, coupon=coupon, convention=conv, years_to_maturity=Decimal(years)
        )
    )
    assert r_low.yield_to_maturity is not None and r_high.yield_to_maturity is not None
    assert r_low.yield_to_maturity > r_high.yield_to_maturity


@settings(max_examples=50, deadline=None)
@given(
    coupon=st.decimals(min_value=Decimal(0), max_value=Decimal(15), places=2),
    price=st.decimals(min_value=Decimal(60), max_value=Decimal(125), places=2),
    mat_years=st.integers(min_value=2, max_value=10),
    call_years=st.integers(min_value=1, max_value=9),
    call_price=st.decimals(min_value=Decimal(100), max_value=Decimal(110), places=2),
)
def test_property_ytw_at_most_ytm(
    coupon: Decimal, price: Decimal, mat_years: int, call_years: int, call_price: Decimal
) -> None:
    if call_years >= mat_years:
        call_years = mat_years - 1
    conv = cp3d.BondConvention("30/360", "semi-annual")
    spec = cp3d.BondSpec(
        price=price,
        coupon=coupon,
        convention=conv,
        years_to_maturity=Decimal(mat_years),
        call_schedule=(cp3d.CallLeg(call_price=call_price, call_years=Decimal(call_years)),),
    )
    res = cp3d.compute_bond_analytics(spec)
    assert res.yield_to_maturity is not None and res.yield_to_worst is not None
    assert res.yield_to_worst <= res.yield_to_maturity


@settings(max_examples=50, deadline=None)
@given(
    coupon=st.decimals(min_value=Decimal("0.50"), max_value=Decimal("15.00"), places=2),
    years=st.integers(min_value=1, max_value=10),
    day_count=st.sampled_from(["ACT/365F", "30/360"]),
)
def test_property_par_bond_identity(coupon: Decimal, years: int, day_count: cp3d.DayCount) -> None:
    conv = cp3d.BondConvention(day_count, "semi-annual")
    loaded = ms._loaded(cp3d.BOND_ANALYTICS) if day_count == "ACT/365F" else None
    res = cp3d.compute_bond_analytics(
        cp3d.BondSpec(
            price=Decimal(100),
            coupon=coupon,
            convention=conv,
            years_to_maturity=Decimal(years),
        ),
        loaded=loaded,
    )
    assert res.yield_to_maturity is not None
    expected = coupon / Decimal(100)
    tol = Decimal("1e-6") if day_count == "ACT/365F" else Decimal("1e-10")
    assert abs(res.yield_to_maturity - expected) < tol


# --- 10. Regression tests for Task 3.1 findings (H1-H5, M6-M10, L11-L12) ------------------------


def test_h1_convention_lock_isolation_and_dedicated_columns():
    """H1: source/prose/Gaps leaks never override conventions; conflicting lock stays unset;
    dedicated T3E.1 columns (`settlement date`, `accrued interest`) and bullets work."""
    # "Annual Report 2024" in T3E.1 `source` must NOT switch semi-annual to annual (P=50 -> 23.53%)
    hand_ytm_p50 = _independent_semiannual_ytm(
        50.0, [(float(i), 3.0 + (100.0 if i == 10 else 0.0)) for i in range(1, 11)]
    )
    doc_src = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| B1 | Co | EUR | 6.00% | 5.0y | Senior | Annual Report 2024 | 2025-06-15 | mid | F |"
        ],
        t3e2_rows=[f"| B1 | 50.00 | {hand_ytm_p50 * 100:.2f}% | — | 3.5 | — | OBS-1 |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_src))["YTM"].status == "agreed"
    assert ms.issues("CP-3D", doc_src) == ()

    # Prose commentary & ## Gaps mentioning ACT/365F or 30/360 or annual must not fabricate a lock
    doc_gaps = (
        "---\nmodule_id: CP-3D\n---\n## Findings\n\n### Convention lock\n"
        "Compounding: semi-annual\nSettlement: coupon-date\n\n"
        "Compared with an annual settlement basis or ACT/365F convention, yields differ.\n\n"
        "### T3E.1 — Instrument\n"
        "| security_id | issuer | currency | coupon | maturity/call | seniority | source "
        "| timestamp | quote_type | freshness |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| B1 | Alpha | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |\n\n"
        "### T3E.2 — Snapshot\n"
        "| security_id | bid/mid/ask or evaluated price | yield | spread/OAS/DM "
        "| duration | benchmark | observation ID |\n"
        "|---|---|---|---|---|---|---|\n"
        "| B1 | 100.00 | 6.00% | — | 4.2 | — | OBS-1 |\n\n"
        "## Gaps\nMissing day_count (unclear whether ACT/365F or 30/360 applies).\n"
    )
    out_gaps = ms.run("CP-3D", doc_gaps)
    assert out_gaps[0].status == "not checked"
    assert "day_count" in out_gaps[0].reason

    # Conflicting day counts inside convention lock -> ambiguous/unset -> not checked
    doc_conflict = doc_gaps.replace(
        "Compounding: semi-annual", "Day count: ACT/365F or 30/360\nCompounding: semi-annual"
    )
    out_conflict = ms.run("CP-3D", doc_conflict)
    assert out_conflict[0].status == "not checked"
    assert "day_count" in out_conflict[0].reason

    # Bullet convention lock + dedicated T3E.1 `settlement date` and `accrued interest` columns
    hand_ytm = _independent_semiannual_ytm(
        100.00, [(0.5 + i, 3.0 + (100.0 if i == 9 else 0.0)) for i in range(10)]
    )
    doc_cols = (
        "---\nmodule_id: CP-3D\n---\n## Findings\n\n### Convention lock\n"
        "- 30/360, semi-annual\n\n"
        "### T3E.1 — Instrument\n"
        "| security_id | issuer | currency | coupon | maturity/call | seniority | source "
        "| timestamp | quote_type | freshness | settlement date | accrued interest |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
        "| B1 | Alpha | EUR | 6.0% | 2030-06-15 | Senior | BBG | 2025-09-15 | mid "
        "| Fresh | 2025-09-15 | 1.50 |\n\n"
        "### T3E.2 — Snapshot\n"
        "| security_id | bid/mid/ask or evaluated price | yield | spread/OAS/DM "
        "| duration | benchmark | observation ID |\n"
        "|---|---|---|---|---|---|---|\n"
        f"| B1 | 98.50 | {hand_ytm * 100:.2f}% | — | 4.1 | — | OBS-1 |\n"
    )
    assert _by_figure(ms.run("CP-3D", doc_cols))["YTM"].status == "agreed"


def test_h2_dated_call_schedule_eom_offcycle_and_no_dated_horizon_mix():
    """H2: dated_call_schedule anchors at maturity_date (EOM & off-cycle) and never mixes
    dated dirty prices with unshifted horizon call schedules."""
    # EOM case: maturity 2030-08-31, call 2026-02-28 @ 102, settle 2025-09-15, 30/360
    conv = cp3d.BondConvention("30/360", "semi-annual", settlement_date=date(2025, 9, 15))
    spec_eom = cp3d.BondSpec(
        price=Decimal("104.0"),
        coupon=Decimal("8.0"),
        convention=conv,
        maturity_date=date(2030, 8, 31),
        call_schedule=(cp3d.CallLeg(Decimal("102.0"), call_date=date(2026, 2, 28)),),
    )
    res_eom = cp3d.compute_bond_analytics(spec_eom)
    yf_period = cp3d.year_fraction_30_360(date(2025, 8, 31), date(2026, 2, 28))
    w1_true = cp3d.year_fraction_30_360(date(2025, 9, 15), date(2026, 2, 28)) / yf_period
    acc_true = (
        Decimal("4.0") * cp3d.year_fraction_30_360(date(2025, 8, 31), date(2025, 9, 15)) / yf_period
    )
    ytc_true = cp3d.solve_yield_decimal(Decimal("104.0") + acc_true, ((w1_true, Decimal("106.0")),))
    assert ytc_true is not None and res_eom.yield_to_worst is not None
    assert abs(res_eom.yield_to_worst - ytc_true) < Decimal("1e-12")

    # Off-cycle call: maturity 2030-06-15, settle 2025-09-15, call 2026-07-01 @ 102 (16d off)
    spec_off = cp3d.BondSpec(
        price=Decimal("104.0"),
        coupon=Decimal("8.0"),
        convention=conv,
        maturity_date=date(2030, 6, 15),
        call_schedule=(cp3d.CallLeg(Decimal("102.0"), call_date=date(2026, 7, 1)),),
    )
    res_off = cp3d.compute_bond_analytics(spec_off)
    w_call_expected = 1.5 + (16.0 / 180.0)
    stub_cf_expected = 102.0 + 4.0 * (16.0 / 180.0)
    ytc_off_hand = _independent_semiannual_ytm(
        106.0, [(0.5, 4.0), (1.5, 4.0), (w_call_expected, stub_cf_expected)]
    )
    assert res_off.yield_to_worst is not None
    assert abs(float(res_off.yield_to_worst) - ytc_off_hand) < 1e-7

    # Dated mid-coupon bond with call_years (no call_date) must NOT mix dated dirty price w/ horizon
    spec_mixed = cp3d.BondSpec(
        price=Decimal("104.0"),
        coupon=Decimal("8.0"),
        convention=conv,
        maturity_date=date(2030, 6, 15),
        call_schedule=(cp3d.CallLeg(Decimal("102.0"), call_years=Decimal(1)),),
    )
    res_mixed = cp3d.compute_bond_analytics(spec_mixed)
    assert res_mixed.yield_to_worst is None


def test_h3_call_schedule_nc_make_whole_and_at_par():
    """H3: NC1 @ 102 parses as 1y call; NC2 without price and make-whole are never dropped;
    `@ par` and `at par` parse as 100."""
    doc_nc1 = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| B1 | Co | EUR | 8.0% | 5.0y; NC1 @ 102 | Senior | BBG | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=["| B1 | 105.00 | YTW 6.80% | — | 1.0 | — | OBS-1 |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_nc1))["YTW"].status == "disagreed"

    for mat_cell in (
        "2030-06-15; NC2",
        "2030-06-15; make-whole @ T+50",
        "2030-06-15; call 2026-06-15 @ 102, make-whole",
    ):
        doc_err = _handoff(
            conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
            t3e1_rows=[
                f"| B1 | Co | EUR | 8.0% | {mat_cell} | Senior | BBG | 2025-06-15 | mid | Fresh |"
            ],
            t3e2_rows=["| B1 | 105.00 | YTW 4.80% | — | 1.0 | — | OBS-1 |"],
        )
        assert _by_figure(ms.run("CP-3D", doc_err))["YTW"].status == "not checked"

    doc_par = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            (
                "| B1 | Co | EUR | 8.0% | 2030-06-15; call 2026-06-15 @ par, 2027-06-15 at par "
                "| Senior | BBG | 2025-06-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=["| B1 | 105.00 | YTW 2.89% | — | 1.0 | — | OBS-1 |"],
    )
    # 105 dirty, 2 periods (4 at w=1, 104 at w=2): ( -4 + sqrt(16+4*104*105) )/208 -> y = 2.8891%
    assert _by_figure(ms.run("CP-3D", doc_par))["YTW"].status == "agreed"


def test_h4_ytc_wiring_suffix_labels_and_paren_negative_yield():
    """H4: YTC is checked, suffix-labeled yields (`6.80% YTM / 4.80% YTW`, `4.80% YTC`) work,
    and `(0.25%)` parses as -0.25%."""
    doc_suffix = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            (
                "| B1 | Co | EUR | 8.0% | 2030-06-15; call 2026-06-15 @ 102.0 "
                "| Senior | BBG | 2025-06-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=["| B1 | 105.00 | 6.80% YTM / 4.80% YTW | 180 bps | 0.96 | 3.00% | OBS-1 |"],
    )
    by_s = _by_figure(ms.run("CP-3D", doc_suffix))
    assert by_s["YTM"].status == "agreed"
    assert by_s["YTW"].status == "agreed"
    assert by_s["Spread"].status == "agreed"

    doc_ytc_bad = doc_suffix.replace("6.80% YTM / 4.80% YTW", "YTM 6.80% / YTC 9.99%")
    by_ytc = _by_figure(ms.run("CP-3D", doc_ytc_bad))
    assert by_ytc["YTM"].status == "agreed"
    assert by_ytc["YTC"].status == "disagreed"

    doc_ytc_good = doc_suffix.replace("6.80% YTM / 4.80% YTW", "4.80% YTC")
    assert _by_figure(ms.run("CP-3D", doc_ytc_good))["YTC"].status == "agreed"

    p_neg = 100.0 / ((1.0 - 0.0025 / 2.0) ** 4)
    for neg_yield in ("(0.25%)", "(0.25)%"):
        doc_paren = _handoff(
            conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
            t3e1_rows=["| B1 | Co | EUR | 0.0% | 2.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
            t3e2_rows=[f"| B1 | {p_neg:.4f} | {neg_yield} | (30) bps | 2.0 | 0.05% | OBS-1 |"],
        )
        by_p = _by_figure(ms.run("CP-3D", doc_paren))
        assert by_p["YTM"].status == "agreed", neg_yield
        assert by_p["Spread"].status == "agreed", neg_yield


def test_h5_breakeven_cell_formats():
    """H5: parenthesized labels, p.a., `over 5y`, `cumulative 5y:`, and `5y cum:` parse cleanly."""
    cases = [
        ("15.59% (cumulative) / 3.33% (annual)", "agreed", "agreed"),
        ("Annual: 3.33%; 5y cumulative: 99.00%", "agreed", "disagreed"),
        ("Annual: 3.33%; cumulative 5y: 99.00%", "agreed", "disagreed"),
        ("3.33% annual / 5y cum: 99.00%", "agreed", "disagreed"),
        ("3.33% p.a. (99.00% over 5y)", "agreed", "disagreed"),
        ("Cumulative (5y): 15.59% / 3.33% p.a.", "agreed", "agreed"),
    ]
    for be_text, ann_exp, cum_exp in cases:
        doc = _handoff(
            conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
            t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
            t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS-1 |"],
            t3e5_rows=[f"| B1 | Break-even default | 5.0y | 40% | 4.00% | {be_text} | F1 | Lim |"],
        )
        by_fig = _by_figure(ms.run("CP-3D", doc))
        assert by_fig["Break-even default (annual)"].status == ann_exp, be_text
        assert by_fig["Break-even default (cumulative)"].status == cum_exp, be_text


def test_m6_to_m10_and_l11_l12_regressions():
    """Regressions for M6 (past calls), M7 (row ValueError isolation), M8 (non-callable prefix),
    M9 (dirty/accrued inline & bid/mid), M10 (LGD guard & Path B recovery validation), L11/L12."""
    # M6: elapsed past call ignored when computing YTW
    spec_past = cp3d.BondSpec(
        price=Decimal("104.0"),
        coupon=Decimal("8.0"),
        convention=cp3d.BondConvention("30/360", "semi-annual", settlement_date=date(2025, 6, 15)),
        maturity_date=date(2030, 6, 15),
        call_schedule=(
            cp3d.CallLeg(Decimal("104.0"), call_date=date(2024, 6, 15)),
            cp3d.CallLeg(Decimal("102.0"), call_date=date(2026, 6, 15)),
        ),
    )
    res_past = cp3d.compute_bond_analytics(spec_past)
    assert res_past.yield_to_worst is not None
    assert len(res_past.call_yields) == 1

    # M7: per-row ValueError isolation (>1000 period row doesn't mask other rows' disagreements)
    doc_multi = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            "| GOOD-WRONG | A | EUR | 6.0% | 2030-06-15 | Senior | BBG | 2025-06-15 | mid | F |",
            "| ULTRA-LONG | B | EUR | 6.0% | 2600-06-15 | Senior | BBG | 2025-06-15 | mid | F |",
        ],
        t3e2_rows=[
            "| GOOD-WRONG | 100.00 | 9.00% | — | 4.2 | — | OBS-1 |",
            "| ULTRA-LONG | 100.00 | 6.00% | — | 16.0 | — | OBS-2 |",
        ],
    )
    out_multi = ms.run("CP-3D", doc_multi)
    by_row = {(o.row, o.figure): o for o in out_multi}
    assert by_row[("GOOD-WRONG", "YTM")].status == "disagreed"
    assert by_row[("ULTRA-LONG", "Yield / Spread")].status == "not checked"
    assert len(ms.issues("CP-3D", doc_multi)) == 1

    # M8: Non-callable prefix before callable keyword does not shift maturity index
    doc_nc_prefix = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            (
                "| B1 | Co | EUR | 8.0% | Non-callable until 2026-06-15; callable 2026-06-15 @ 102,"
                " maturing 2030-06-15 | Senior | BBG | 2025-06-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=["| B1 | 105.00 | YTM 6.80% / YTW 4.80% | — | 0.96 | — | OBS-1 |"],
    )
    by_ncp = _by_figure(ms.run("CP-3D", doc_nc_prefix))
    assert by_ncp["YTM"].status == "agreed"
    assert by_ncp["YTW"].status == "agreed"

    # M9: inline dirty/accrued note & bid/mid pair selects mid (100.00), not avg (99.00)
    hand_dirty = _independent_semiannual_ytm(
        100.00, [(0.5 + i, 3.0 + (100.0 if i == 9 else 0.0)) for i in range(10)]
    )
    doc_dirty_inline = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-09-15",
        t3e1_rows=[
            "| B1 | Co | EUR | 6.0% | 2030-06-15 | Senior | BBG | 2025-09-15 | mid | Fresh |"
        ],
        t3e2_rows=[
            f"| B1 | 100.00 (dirty; accrued 1.50) | {hand_dirty * 100:.2f}% | — | 4.1 | — | OBS-1 |"
        ],
    )
    assert _by_figure(ms.run("CP-3D", doc_dirty_inline))["YTM"].status == "agreed"

    for price_str in ("98.00 / 100.00 (bid/mid)", "bid 98.00 / mid 100.00"):
        doc_bm = _handoff(
            conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
            t3e1_rows=[
                "| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | bid/mid | Fresh |"
            ],
            t3e2_rows=[f"| B1 | {price_str} | 6.00% | 200 bps | 4.2 | 4.00% | OBS-1 |"],
        )
        assert _by_figure(ms.run("CP-3D", doc_bm))["YTM"].status == "agreed", price_str

    # M10: LGD guard (prefer explicit recovery; LGD-only -> not checked) & Path B 0..1 validation
    doc_lgd = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS-1 |"],
        t3e5_rows=[
            "| B1 | Break-even | 5.0y | LGD 60% (recovery 40%) | 4.00% | 3.33% annual | F1 | Lim |"
        ],
    )
    assert _by_figure(ms.run("CP-3D", doc_lgd))["Break-even default (annual)"].status == "agreed"
    doc_lgd_only = doc_lgd.replace("LGD 60% (recovery 40%)", "LGD 60%")
    assert _by_figure(ms.run("CP-3D", doc_lgd_only))["Break-even default"].status == "not checked"

    bad_rec_spec = cp3d.BondSpec(
        price=Decimal("90.0"),
        coupon=Decimal("6.0"),
        convention=cp3d.BondConvention("30/360", "semi-annual"),
        years_to_maturity=Decimal("5.0"),
        benchmark_yield=Decimal("0.04"),
        recovery=Decimal(40),
        horizon_years=Decimal("5.0"),
    )
    try:
        cp3d.compute_bond_analytics(bad_rec_spec)
    except ValueError as err:
        assert "between 0 and 1" in str(err)
    else:
        raise AssertionError("Path B must reject recovery outside [0, 1]")

    # L11: decimal recovery "0.4" (places=1) slack + N/A on negative spread
    doc_rec04 = doc_lgd.replace("LGD 60% (recovery 40%)", "0.4").replace(
        "3.33% annual", "3.63% annual"
    )
    assert _by_figure(ms.run("CP-3D", doc_rec04))["Break-even default (annual)"].status == "agreed"

    p_neg = 100.0 / ((1.0 - 0.0025 / 2.0) ** 4)
    doc_neg_na = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 0.0% | 2.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=[f"| B1 | {p_neg:.4f} | -0.25% | -30 bps | 2.0 | 0.05% | OBS-1 |"],
        t3e5_rows=["| B1 | Break-even default | 2.0y | 40% | 0.05% | N/A | F1 | Neg spread |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_neg_na))["Break-even default"].status == "agreed"

    # L12: spread_error preserves stated cell
    doc_oas = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | OAS 195 bps | 4.2 | — | OBS-OAS |"],
    )
    sp_out = _by_figure(ms.run("CP-3D", doc_oas))["Spread"]
    assert sp_out.status == "not checked" and sp_out.stated == "OAS 195 bps"


def test_r2_m1_to_l5_regressions():
    """Round 2 regressions: M1 balanced-paren inline call split, M2 yield suffix/prefix pairs,
    L3 breakeven qualifier words, L4 KV convention table ignoring Source, L5 (0.10) recovery."""
    # R2-1 (M1): balanced parenthetical before call keyword splits cleanly; inside parens does not
    doc_nc1 = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| B1 | Co | EUR | 8.0% | 5.0y (USD) NC1 @ 102 | Senior | BBG | 2025-06-15 | mid | F |"
        ],
        t3e2_rows=["| B1 | 105.00 | 6.80% | — | 1.0 | — | OBS-1 |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_nc1))["YTW"].status == "disagreed"

    doc_nc2 = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| B1 | Co | EUR | 8.0% | 5.0y (Senior) NC2 | Senior | BBG | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=["| B1 | 105.00 | 6.80% | — | 1.0 | — | OBS-1 |"],
    )
    ytw_nc2 = _by_figure(ms.run("CP-3D", doc_nc2))["YTW"]
    assert ytw_nc2.status == "not checked" and "callable" in ytw_nc2.reason.casefold()

    doc_dated_paren = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            (
                "| B1 | Co | EUR | 8.0% | 2030-06-15 (5.0y) callable 2026-06-15 @ 102 "
                "| Senior | BBG | 2025-06-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=["| B1 | 105.00 | YTM 6.80% / YTW 4.80% | — | 1.0 | — | OBS-1 |"],
    )
    by_dp = _by_figure(ms.run("CP-3D", doc_dated_paren))
    assert by_dp["YTM"].status == "agreed" and by_dp["YTW"].status == "agreed"

    assert cp3d._split_inline_call("(callable 2026-06-15 @ 102)") == ["(callable 2026-06-15 @ 102)"]
    assert cp3d._split_inline_call("2030-06-15 (note: callable 2026-06-15 @ 102)") == [
        "2030-06-15 (note: callable 2026-06-15 @ 102)"
    ]

    # R2-2 (M2): space-separated suffix yields & mixed prefix/suffix combinations never swap YTM/YTW
    tables = ms._loaded(cp3d.BOND_ANALYTICS).tables
    for y_cell in (
        "6.80% YTM 4.80% YTW",
        "YTM 6.80% YTW 4.80%",
        "6.80% YTM / 4.80% YTW",
        "6.80% (YTM) / 4.80% (YTW)",
        "YTM: 6.80% / 4.80% YTW",
        "2030 YTM 6.80% YTW 4.80%",
    ):
        assert cp3d._parse_yield_cell(y_cell, tables) == ("6.80%", "4.80%", None, None), y_cell
    doc_space_yield = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            (
                "| B1 | Co | EUR | 8.0% | 2030-06-15; call 2026-06-15 @ 102 "
                "| Senior | BBG | 2025-06-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=["| B1 | 105.00 | 6.80% YTM 4.80% YTW | — | 1.0 | — | OBS-1 |"],
    )
    by_sy = _by_figure(ms.run("CP-3D", doc_space_yield))
    assert by_sy["YTM"].status == "agreed" and by_sy["YTW"].status == "agreed"

    # R2-3 (L3): intervening qualifier words in break-even cell preserve annual vs cumulative
    assert cp3d._parse_breakeven_cell(
        "Cumulative break-even: 15.59%; annual break-even: 3.33%", "Break-even default", tables
    ) == (False, "3.33%", "15.59%")
    doc_be_qual = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS-1 |"],
        t3e5_rows=[
            (
                "| B1 | Break-even default | 5.0y | 40% | 4.00% "
                "| Cumulative break-even: 15.59%; annual break-even: 3.33% | F1 | Lim |"
            )
        ],
    )
    by_beq = _by_figure(ms.run("CP-3D", doc_be_qual))
    assert by_beq["Break-even default (annual)"].status == "agreed"
    assert by_beq["Break-even default (cumulative)"].status == "agreed"

    # L4: KV Convention lock table with Source column containing "Annual Report 2024"
    conv_kv = (
        "| Parameter | Value | Source |\n"
        "|---|---|---|\n"
        "| Day count | 30/360 | Annual Report 2024 |\n"
        "| Compounding | semi-annual | Annual Report 2024 |\n"
        "| Settlement | 2025-06-15 | Annual Report 2024 |"
    )
    doc_kv_conv = _handoff(
        conventions=conv_kv,
        t3e1_rows=[
            "| B1 | Co | EUR | 6.0% | 2030-06-15 | Senior | BBG | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=["| B1 | 100.00 | 6.00% | — | 4.2 | — | OBS-1 |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_kv_conv))["YTM"].status == "agreed"

    # L5: parenthesized negative decimal recovery "(0.10)" rejected as outside [0, 1]
    for rec_cell in ("(0.10)", "recovery (0.10)"):
        parsed_rec, rec_err = cp3d._parse_recovery(rec_cell, tables)
        assert parsed_rec is None and rec_err is not None and "outside 0 to 1" in rec_err
    doc_paren_neg_rec = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS-1 |"],
        t3e5_rows=["| B1 | Break-even default | 5.0y | (0.10) | 4.00% | 3.33% annual | F1 | Lim |"],
    )
    be_neg_rec = _by_figure(ms.run("CP-3D", doc_paren_neg_rec))["Break-even default"]
    assert be_neg_rec.status == "not checked" and "outside 0 to 1" in be_neg_rec.reason


def test_r3_m1_and_l1_to_l3_regressions():
    """Round 3 regressions: M-R2-1 (parenthesized negative % recovery & unclosed parens),
    L-R2-1 (non-yield prefix numbers before YTM/YTW), L-R2-2 (`(0.25)%`),
    L-R2-3 (Ny break-even & underscore Source_Document column in Convention lock).
    """
    tables = ms._loaded(cp3d.BOND_ANALYTICS).tables

    # M-R2-1: parenthesized negative % recovery -> rejected (0%..100%), malformed -> unparsed
    for neg_pct_rec in ("recovery (10%)", "recovery (10)%", "(10%) recovery", "(10)% recovery"):
        parsed_rec, rec_err = cp3d._parse_recovery(neg_pct_rec, tables)
        assert parsed_rec is None and rec_err is not None and "0% and 100%" in rec_err, neg_pct_rec
    for bad_rec in ("recovery (10%", "(10%", "B1 recovery"):
        parsed_rec, rec_err = cp3d._parse_recovery(bad_rec, tables)
        assert parsed_rec is None and rec_err is not None and "cannot be parsed" in rec_err, bad_rec

    doc_paren_pct_rec = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 6.0% | 5.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| B1 | 100.00 | 6.00% | 200 bps | 4.2 | 4.00% | OBS-1 |"],
        t3e5_rows=[
            "| B1 | Break-even default | 5.0y | recovery (10%) | 4.00% | 3.33% annual | F1 | Lim |"
        ],
    )
    be_pct_neg = _by_figure(ms.run("CP-3D", doc_paren_pct_rec))["Break-even default"]
    assert be_pct_neg.status == "not checked" and "0% and 100%" in be_pct_neg.reason

    # L-R2-1: prefix tokens (years, bond IDs, NC2, coupons, ISO dates) before YTM/YTW
    for y_cell in (
        "2030 YTM 6.80% YTW 4.80%",
        "B1 YTM 6.80% YTW 4.80%",
        "NC2 YTM 6.80% YTW 4.80%",
        "5.0% (coupon) YTM 6.80% YTW 4.80%",
        "2030-06-15 YTM 6.80% YTW 4.80%",
    ):
        assert cp3d._parse_yield_cell(y_cell, tables) == ("6.80%", "4.80%", None, None), y_cell
    assert cp3d._parse_yield_cell("YTM 6.80 / YTW 4.80", tables) == ("6.80", "4.80", None, None)
    assert cp3d._parse_yield_cell("YTM 6% / YTW 4%", tables) == ("6%", "4%", None, None)

    doc_prefix_num = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15",
        t3e1_rows=[
            (
                "| B1 | Co | EUR | 8.0% | 2030-06-15; call 2026-06-15 @ 102 "
                "| Senior | BBG | 2025-06-15 | mid | Fresh |"
            )
        ],
        t3e2_rows=["| B1 | 105.00 | 2030 YTM 6.80% YTW 4.80% | — | 1.0 | — | OBS-1 |"],
    )
    by_pn = _by_figure(ms.run("CP-3D", doc_prefix_num))
    assert by_pn["YTM"].status == "agreed" and by_pn["YTW"].status == "agreed"

    # L-R2-2: `(0.25)%` (`%` outside parens)
    parsed_p = cp3d._parse_decimal_token("(0.25)%")
    assert parsed_p is not None and parsed_p.value == Decimal("-0.25")
    assert cp3d._parse_yield_cell("(0.25)%", tables) == (None, None, None, "(0.25)%")
    assert cp3d._parse_yield_cell("YTM (0.25)% / (0.30)% YTW", tables) == (
        "(0.25)%",
        "(0.30)%",
        None,
        None,
    )
    p_neg = 100.0 / ((1.0 - 0.0025 / 2.0) ** 4)
    doc_pct_out = _handoff(
        conventions="Day count: 30/360\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| B1 | Co | EUR | 0.0% | 2.0y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=[f"| B1 | {p_neg:.4f} | (0.25)% | (30) bps | 2.0 | 0.05% | OBS-1 |"],
    )
    by_po = _by_figure(ms.run("CP-3D", doc_pct_out))
    assert by_po["YTM"].status == "agreed" and by_po["Spread"].status == "agreed"

    # L-R2-3: Ny break-even & underscore Source_Document in Convention lock table
    assert cp3d._parse_breakeven_cell("21y break-even: 15.59%", "Break-even default", tables) == (
        False,
        None,
        "15.59%",
    )
    assert cp3d._parse_breakeven_cell(
        "21y break-even: 15.59%; annual break-even: 3.33%", "Break-even default", tables
    ) == (False, "3.33%", None)
    assert cp3d._conv_table_chunks(
        (["Security", "Convention", "Source_Document"], [["B1", "30/360", "Annual Report 2024"]])
    ) == ["B1 30/360"]

    conv_underscore = (
        "| Parameter | Value | Source_Document |\n"
        "|---|---|---|\n"
        "| Day count | 30/360 | Annual Report 2024 |\n"
        "| Compounding | semi-annual | Annual Report 2024 |\n"
        "| Settlement | 2025-06-15 | Annual Report 2024 |"
    )
    doc_conv_u = _handoff(
        conventions=conv_underscore,
        t3e1_rows=[
            "| B1 | Co | EUR | 6.0% | 2030-06-15 | Senior | BBG | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=["| B1 | 100.00 | 6.00% | — | 4.2 | — | OBS-1 |"],
    )
    assert _by_figure(ms.run("CP-3D", doc_conv_u))["YTM"].status == "agreed"


def _benchmark_case(snapshot_bench, risk_bench, spread="+100 bps", breakeven="1.67% annual"):
    return _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=[
            "| PAR | Fixture | EUR | 6.00% | 5y | Senior | Quote | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=[f"| PAR | 100.00 | YTM 6.00% | {spread} | — | {snapshot_bench} | OBS-1 |"],
        t3e5_rows=[
            f"| PAR | break-even default | 5y | 40% | {risk_bench} | {breakeven} | F-1 | Model |"
        ],
    )


def test_cp3d_uses_selected_benchmark_yield_for_spread_and_break_even():
    # 6% par yield less 5% gives +100 bps. 1% / (1 - 40%) gives 1.66667% per year.
    for benchmark in (
        "4.00% coupon Bund yielding 5.00%",
        "4.00% coupon 5.00% yield",
        "yield 5.00% coupon 4.00%",
        "UST 4.00%; selected Bund 5.00%",
        "UST 4.00% (not selected); selected Bund 5.00%",
    ):
        for snapshot, risk in ((benchmark, "—"), ("—", benchmark)):
            doc = _benchmark_case(snapshot, risk)
            outcomes = _by_figure(ms.run("CP-3D", doc))
            assert outcomes["Break-even default (annual)"].status == "agreed"
            assert abs(outcomes["Break-even default (annual)"].recomputed - 5 / 3) < 1e-6
            wrong = _benchmark_case(snapshot, risk, "+200 bps", "3.33% annual")
            rejected = _by_figure(ms.run("CP-3D", wrong))
            assert rejected["Break-even default (annual)"].status == "disagreed"
            if snapshot != "—":
                assert outcomes["Spread"].recomputed == 100.0
                assert rejected["Spread"].status == "disagreed"


def test_cp3d_unresolved_benchmark_does_not_validate_a_claimed_spread_or_default_rate():
    for bench in ("UST 4.00%; Bund 5.00%", "Bund coupon 4.00%"):
        for snapshot, risk in ((bench, "—"), ("—", bench), ("5.00%", bench)):
            outcomes = _by_figure(ms.run("CP-3D", _benchmark_case(snapshot, risk)))
            assert outcomes["Break-even default"].status == "not checked"
            assert "benchmark" in outcomes["Break-even default"].reason.lower()
            if snapshot == bench:
                assert outcomes["Spread"].status == "not checked"


def test_cp3d_respects_quote_labels_and_the_risk_rows_own_benchmark():
    # Ten semiannual payments of 3, plus principal of 100, price 101.
    expected = _independent_semiannual_ytm(101, [(i, 103 if i == 10 else 3) for i in range(1, 11)])
    assert abs(100 * expected - 5.766931249) < 1e-7
    doc = _benchmark_case("4.00%", "5.00%", "+200 bps")
    for ordered in ("mid 101.00 / bid 100.00 / ask 102.00", "ask 102.00 / bid 100.00 / mid 101.00"):
        wrong = doc.replace("| 100.00 |", f"| {ordered} |")
        outcomes = _by_figure(ms.run("CP-3D", wrong))
        assert outcomes["YTM"].status == outcomes["Spread"].status == "disagreed"
        assert outcomes["YTM"].recomputed == round(100 * expected, 4)
        assert abs(outcomes["Spread"].recomputed - (expected - 0.04) * 10000) < 0.01
    risk_doc = doc.replace("1.67% annual", "1.67% annual / 8.06% cumulative")
    good = _by_figure(ms.run("CP-3D", risk_doc))
    assert good["Spread"].recomputed == 200
    assert good["Break-even default (annual)"].status == "agreed"
    assert good["Break-even default (cumulative)"].status == "agreed"
    wrong_risk = risk_doc.replace("1.67% annual / 8.06%", "3.33% annual / 15.59%")
    bad = _by_figure(ms.run("CP-3D", wrong_risk))
    assert bad["Break-even default (annual)"].status == "disagreed"
    assert bad["Break-even default (cumulative)"].status == "disagreed"


def test_cp3d_does_not_check_non_simple_spreads_as_yield_minus_benchmark():
    for quote in ("OAS 200 bps", "discount margin 200 bps", "DM 200 bps", "Z-spread 200 bps"):
        outcome = _by_figure(ms.run("CP-3D", _benchmark_case("4.00%", "—", quote)))["Spread"]
        assert outcome.status == "not checked"
        assert outcome.stated == quote and outcome.recomputed is None
    spread = _by_figure(ms.run("CP-3D", _benchmark_case("4.00%", "—", "+200 bps")))["Spread"]
    assert spread.status == "agreed" and spread.recomputed == 200


def test_cp3d_missing_selected_risk_yield_preserves_the_gap():
    # The UST spread is 200 bps. Reusing it would agree to 3.33% annual and 15.59% cumulative.
    rates = "3.33% annual / 15.59% cumulative"
    for risk in (
        "Selected Bund yield unavailable",
        "Not supplied: the selected Bund yield is missing",
        "Selected Bund yield unavailable (last observation 4.00%)",
    ):
        outcomes = _by_figure(
            ms.run("CP-3D", _benchmark_case("UST 4.00%", risk, "+200 bps", rates))
        )
        assert outcomes["Spread"].status == "agreed"
        gap = outcomes["Break-even default"]
        assert gap.status == "not checked" and gap.recomputed is None
        assert risk in gap.reason
        assert "Break-even default (annual)" not in outcomes
        assert "Break-even default (cumulative)" not in outcomes

    for risk in ("", "—", "T3E.2 spread"):
        outcomes = _by_figure(
            ms.run("CP-3D", _benchmark_case("UST 4.00%", risk, "+200 bps", rates))
        )
        assert outcomes["Break-even default (annual)"].status == "agreed"
        assert outcomes["Break-even default (cumulative)"].status == "agreed"
