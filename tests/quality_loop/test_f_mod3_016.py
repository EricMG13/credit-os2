"""D-MOD3-005 / T-MOD3-016-E03: a fiscal label with an unknown year end invents no period lag.
Owner decision D170: a lag is contradicted only from a written date or a stated year end; a fiscal
label is reported as not checked."""

import pytest

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts_cp1c import _by_figure, _doc

FIGURE = "Comparability (period lag): Peer A"


def _comps(peer: str, borrower: str | None = None) -> str:
    own = f"| Borrower Co (borrower) | 900 | 9.0x | {borrower} | Reported | Comparable |\n"
    return _doc(
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        f"{own if borrower else ''}"
        f"| Peer A | 800 | 8.0x | {peer} | Reported | Comparable |\n\n"
    )


def _cp1(end: str) -> dict[str, str]:
    table = "### T4.2 Entity period key\n\n| Period | Start | End |\n|---|---|---|\n"
    return {"CP-1": f"{table}| LTM | 2024-10-01 | {end} |\n\n"}


def test_fiscal_label_not_calendar() -> None:
    # SYNTHETIC. Peer A's fiscal 2024 ends 2025-03-31, which the label does not say; the issuer's
    # LTM ends 2025-09-30, so the true lag is 6 months: not more than 6.
    text, upstream = _comps("FY2024"), _cp1("2025-09-30")
    found = _by_figure(text, upstream=upstream)
    assert found[FIGURE].status == "not checked", found[FIGURE].reason
    assert "fiscal label" in (found[FIGURE].reason or "")
    assert not [issue for issue in ms.issues("CP-1C", text, upstream) if "period lag" in issue]


@pytest.mark.parametrize(
    ("peer", "borrower", "cp1_end", "status"),
    [
        # Written dates, and a year end the cell states: 2024-03-31 lags 2025-09-30 by 18 months.
        ("2024-03-31", None, "2025-09-30", "contradicted"),
        ("31 March 2024", None, "2025-09-30", "contradicted"),
        ("FY2024 (year ended 31 March 2024)", None, "2025-09-30", "contradicted"),
        ("2024-03-31", "2025-09-30", None, "contradicted"),
        # A fiscal label on either side states no end.
        ("Q1 FY2024", None, "2025-09-30", "not checked"),
        ("LTM Q3 2023", None, "2025-09-30", "not checked"),
        ("2024-03-31", None, "FY2025", "not checked"),
        ("2024-03-31", "FY2025", None, "not checked"),
    ],
)
def test_a_lag_needs_both_ends_written(
    peer: str, borrower: str | None, cp1_end: str | None, status: str
) -> None:
    upstream = _cp1(cp1_end) if cp1_end else None
    found = _by_figure(_comps(peer, borrower), upstream=upstream)
    assert found[FIGURE].status == status, found[FIGURE].reason


def test_written_ends_within_six_months_report_nothing() -> None:
    assert FIGURE not in _by_figure(_comps("2025-03-31"), upstream=_cp1("2025-09-30"))
