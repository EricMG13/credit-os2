"""CP-2G T2H.6 net leverage check under the negative-cash ruling (ANALYTICAL-Q-003).

docs/rulings/2026-11-13-negative-cash-not-calculable.md points 1 and 4: a forecast year whose
closing cash is known and below zero publishes net leverage as the gap, so the check accepts the
gap and does not send it back; zero, positive and missing cash are unchanged.
"""

from __future__ import annotations

from test_method_scripts import METRICS, MODEL, cp2g

from deploy_workflow import method_scripts as ms

GAP = "Not calculable: cash is negative before funding"
FIGURE = "Net leverage (FY2025, Base)"


def _text(stated_net: str, closing: str = "4,800 / (310)") -> str:
    model = dict(MODEL)
    model[("FY2025", "Base")] = ("1,000", "300", "5,000 / 400", "0", "200", "350", closing)
    model[("FY2026", "Base")] = ("1,100", "350", closing, "100", "300", "330", "4,600 / 650")
    metrics = dict(METRICS)
    metrics[("FY2025", "Base")] = (f"4.8x / {stated_net}", "2.9x", "6.25%")
    return cp2g(model, metrics)


def _outcome(text: str):
    (found,) = [o for o in ms.run("CP-2G", text) if o.figure == FIGURE]
    return found


def _flagged(text: str) -> bool:
    return any("FY2025, Base" in i and "Net leverage" in i for i in ms.issues("CP-2G", text))


def test_ruled_gap_is_agreed_and_not_sent_back():
    text = _text(GAP)
    found = _outcome(text)
    assert found.status == "agreed"
    assert found.recomputed is None
    assert "cash is negative before funding" in found.reason
    assert not _flagged(text)


def test_nm_gap_is_agreed():
    found = _outcome(_text("n.m."))
    assert found.status == "agreed"
    assert "cash is negative before funding" in found.reason


def test_numeric_net_leverage_is_not_checked_not_disagreed():
    text = _text("5.1x")
    found = _outcome(text)
    assert found.status == "not checked"
    assert "Not calculable: cash is negative before funding" in found.reason
    assert not _flagged(text)


def test_positive_cash_gap_where_value_computable_still_disagreed():
    assert _outcome(_text(GAP, "4,800 / 310")).status == "disagreed"


def test_zero_cash_gap_still_disagreed():
    assert _outcome(_text(GAP, "4,800 / 0")).status == "disagreed"


def test_missing_cash_is_not_agreed_by_the_negative_cash_rule():
    found = _outcome(_text(GAP, "4,800 / —"))
    assert found.status == "not checked"
    assert "negative before funding" not in found.reason
