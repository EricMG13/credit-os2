"""D-MOD3-005 / T-MOD3-016-E03: a fiscal label with an unknown year end invents no period lag."""

from tests.test_method_scripts_cp1c import _by_figure, _doc

FIGURE = "Comparability (period lag): Peer A"


def test_fiscal_label_not_calendar() -> None:
    # SYNTHETIC. Peer A's fiscal 2024 ends 2025-03-31, which the label does not say; the issuer's
    # LTM ends 2025-09-30, so the true lag is 6 months: not more than 6.
    body = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Peer A | 800 | 8.0x | FY2024 | Reported | Comparable |\n\n"
    )
    cp1 = (
        "### T4.2 Entity period key\n\n| Period | Start | End |\n|---|---|---|\n"
        "| LTM Q3 2025 | 2024-10-01 | 2025-09-30 |\n\n"
    )
    found = _by_figure(_doc(body), upstream={"CP-1": cp1})
    assert FIGURE not in found, (found[FIGURE].status, found[FIGURE].reason)
