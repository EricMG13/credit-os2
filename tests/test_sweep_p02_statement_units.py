"""CP-1 statement sums run in millions: each row's Unit cell sets its scale
(docs/rulings/2026-11-13-cp1-deploy-v-method-and-acceptance-check.md, "Own currency").

Expected values are hand-worked. Cash walk, USD millions: 2,045 - 2,441 + 3,171 + 14 = 2,789
(Net Cash Change). Balance sheet: 31,869 + (-6,283) = 25,586 (Total Assets)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from test_cpos_cp1_check import (
    BALANCE,
    _cp1_issues,
    balance_in_thousands,
    build,
    thousands,
)

OPERATING = "| Net Cash from Operating Activities | 2,045 | 1,375 | USD millions |"


def operating(figure: str, unit: str) -> str:
    base = build()
    text = base.replace(
        OPERATING, f"| Net Cash from Operating Activities | {figure} | 1,375,000 | {unit} |"
    )
    assert text != base
    return text


def adds_up(text: str) -> list[str]:
    return [i for i in _cp1_issues(text) if "add to" in i]


def test_cash_walk_with_operating_in_thousands_closes():
    # 2,045,000 thousands = 2,045 millions, so the walk is the 2,789 above.
    assert adds_up(operating("2,045,000", "USD thousands")) == []


def test_cash_walk_with_operating_mislabelled_thousands_is_refused():
    # 2,045 thousands = 2.045 millions: 2.045 - 2,441 + 3,171 + 14 = 746.045, not 2,789.
    issues = adds_up(operating("2,045", "USD thousands"))
    assert len(issues) == 1 and "T4.5" in issues[0] and "in millions" in issues[0], issues


def test_mixed_walk_off_by_less_than_half_a_million_is_accepted():
    # 2,045,400 thousands = 2,045.4 millions; sum 2,789.4 vs 2,789: 0.4 <= 0.5 (whole rows).
    assert adds_up(operating("2,045,400", "USD thousands")) == []


def test_mixed_walk_off_by_more_than_half_a_million_is_refused():
    # 2,045,600 thousands -> 2,789.6 vs 2,789: difference 0.6 > 0.5.
    issues = adds_up(operating("2,045,600", "USD thousands"))
    assert len(issues) == 1 and "in millions" in issues[0], issues


def total_assets(figure: str, prior: str) -> str:
    base = build()
    old = "| Total Assets | 25,586 | 19,970 | USD millions |"
    assert old in base
    return base.replace(old, f"| Total Assets | {figure} | {prior} | USD thousands |")


def test_total_assets_in_thousands_ties_to_millions_liabilities_and_equity():
    # 25,586,000 thousands = 25,586 millions = 31,869 - 6,283.
    assert adds_up(total_assets("25,586,000", "19,970,000")) == []


def test_total_assets_figure_too_small_for_thousands_is_refused():
    # 25,586 thousands = 25.586 millions, not 25,586.
    issues = adds_up(total_assets("25,586", "19,970"))
    assert issues and "T4.6" in issues[0] and "in millions" in issues[0], issues


def test_all_thousands_balance_sheet_still_ties():
    assert _cp1_issues(balance_in_thousands(thousands(BALANCE))) == ()
