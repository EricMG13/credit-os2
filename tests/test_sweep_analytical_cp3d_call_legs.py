"""ANALYTICAL-Q-021: every call leg in a CP-3D call segment is read or the segment is refused."""

from __future__ import annotations

import pytest

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts_cp3d import _handoff

_CONV = "Day count: 30/360\nCompounding: semi-annual\nSettlement: 2025-06-15\nPrice basis: clean"
# Hand figures: YTC1 6.6823%, YTC2 6.2558%, YTM 6.8035% -> YTW 6.2558% (6.26%).
_L1 = "call 2026-06-15 @ 104"
_L2 = "2027-06-15 @ 102"


def _ytw_status(maturity_cell: str) -> tuple[str, str]:
    doc = _handoff(
        conventions=_CONV,
        t3e1_rows=[
            f"| X | B | USD | 8.0% | {maturity_cell} | Sr | TRACE | 2025-06-15 | mid | Fresh |"
        ],
        t3e2_rows=["| X | 105.00 | YTW 6.26% | n/a | 4 | n/a | O1 |"],
    )
    outs = [o for o in ms.run("CP-3D", doc) if "YTW" in str(o.figure)]
    assert outs
    return str(outs[0].status), str(outs[0].reason or "")


@pytest.mark.parametrize(
    "sep",
    ["; ", ", ", " / ", " then ", " and ", " (then ", " & "],
)
def test_second_call_leg_is_read_never_disagreed(sep: str) -> None:
    tail = _L2 + (")" if sep.endswith("(then ") else "")
    status, reason = _ytw_status(f"2030-06-15; {_L1}{sep}{tail}")
    assert "disagree" not in status.casefold(), reason
    assert status.casefold() in {"agreed", "not checked", "not_checked"}, status


@pytest.mark.parametrize("sep", [" / ", " then ", " and "])
def test_glued_legs_agree_with_hand_ytw(sep: str) -> None:
    status, _ = _ytw_status(f"2030-06-15; {_L1}{sep}{_L2}")
    assert status.casefold() == "agreed"


def test_unrecognised_text_between_legs_is_not_checked() -> None:
    status, reason = _ytw_status(
        "2030-06-15; call 2026-06-15 @ 104 "
        "(stepping down to 102 on 2027-06-15; actually 2027-06-15 @ 102"
    )
    assert "disagree" not in status.casefold(), reason
