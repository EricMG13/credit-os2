"""S7 T3: D666 boundaries and not-run paths that the mutation run found unpinned."""

import library_fixtures as lf
import pytest
from test_qa_s7_recommendation_review import AS_OF, _handoffs
from test_qa_s7_review_run import FOLDER

from deploy_workflow import recommendation_review as rr

USD = ("| GBP | m | 2027", "| USD | m | 2027")
JAN = {"near": "0.0", "late": "4,000.0", "late_date": "2028-01-31"}


@pytest.mark.parametrize(
    ("kwargs", "swap", "as_of", "hit"),
    [
        ({"near": "1,550.1"}, ("", ""), AS_OF, False),  # 3,550.1 equals liquidity: strictly above
        ({"near": "4,000.0"}, ("2027-09-30", "2026-03-31"), AS_OF, True),  # due on the as-of date
        ({"late": "4,000.0"}, ("2027-09-30", "2025-01-01"), AS_OF, True),  # skip, do not stop
        (JAN, ("", ""), AS_OF.replace(month=1), True),  # the window end rolls over the year
        ({"near": "1,500", "late": "2,500"}, USD, AS_OF, False),
    ],
)
def test_window_and_unit_boundaries(kwargs, swap, as_of, hit):
    h = _handoffs(maturity=1, **kwargs)
    h["CP-3C"] = h["CP-3C"].replace(*swap)  # the last case mixes two units: unread, no mark
    assert bool(rr.review(h, as_of).contradictions) is hit


def test_integer_amounts_keep_their_places():
    figures = rr.review(_handoffs(maturity=1, near="1,500", late="2,500"), AS_OF)
    assert "4,000 GBP m" in figures.contradictions[0].figures[0]


def test_reasons_and_review_run_as_of(tmp_path):
    h = _handoffs(maturity=1, near="1,500.0", late="2,500.0")
    assert rr.review({"CP-2": h["CP-2"]}, AS_OF).reason == "the CP-2D, CP-3C handoff is absent"
    assert rr.review(h, AS_OF).reason == ""
    run = lf.make_run(tmp_path / "_engine", FOLDER, as_of="2026-03-31", modules=tuple(h), answers=h)
    assert [c.factor for c in rr.review_run(run).contradictions] == ["Maturity profile"]
