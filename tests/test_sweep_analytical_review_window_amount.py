"""Q-020: maturity window start, one-day query windows, iXBRL fact amounts."""

from datetime import date
from decimal import Decimal

import pytest
import test_qa_s7_recommendation_review as t

from deploy_workflow.inline_xbrl import Fact
from deploy_workflow.intel.leak_guard import build_cpnews_queries, build_pulse_queries
from deploy_workflow.intel.windows import DateWindow

DAY = date(2026, 3, 31)


def test_maturity_dated_on_the_as_of_date_is_inside_the_window():
    r = t._review(t._handoffs(maturity=1, near="1,500.0", late="2,500.0", late_date="2026-03-31"))
    assert r.ran is True
    assert len(r.contradictions) == 1  # 1,500.0 + 2,500.0 = 4,000.0 against liquidity 3,550.1
    assert "4,000.0" in str(r.contradictions[0]) and "3,550.1" in str(r.contradictions[0])


def test_one_day_windows_are_accepted_and_inverted_rejected():
    one = DateWindow(DAY, DAY, "1d")
    assert build_pulse_queries(["Airlines"], one) == ("Airlines 2026-03-31 2026-03-31",)
    assert build_cpnews_queries("Acme Airlines", [], [], one)
    inverted = DateWindow(date(2026, 4, 1), DAY, "bad")
    with pytest.raises(ValueError):
        build_pulse_queries(["Airlines"], inverted)
    with pytest.raises(ValueError):
        build_cpnews_queries("Acme Airlines", [], [], inverted)


def _fact(lexeme, scale=0, negative=False, fmt="ixt:num-dot-decimal"):
    return Fact("f1", "c", "ctx", "u", lexeme, scale, negative, False, fmt, None, None)


def test_fact_amount_scales_and_signs():
    assert _fact("1,234.5", scale=6).amount() == Decimal(1234500000)
    assert _fact("7", scale=3, negative=True).amount() == Decimal(-7000)
    assert _fact("-", fmt="ixt:zerodash").amount() == 0
    assert _fact("anything", fmt="ixt:fixed-zero").amount() == 0
