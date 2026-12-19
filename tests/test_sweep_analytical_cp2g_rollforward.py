"""Q-019: CP-2G roll-forward needs consecutive years; printed-negative flows read by magnitude."""

import test_method_scripts as t

from deploy_workflow import method_scripts as ms


def _status(model, metrics=None):
    kw = {"model": model}
    if metrics is not None:
        kw["metrics"] = metrics
    return {o.figure: o for o in ms.run("CP-2G", t.cp2g(**kw))}


def test_opening_not_checked_across_a_missing_year():
    m = {
        ("FY2025", "Base"): t.MODEL[("FY2025", "Base")],
        ("FY2027", "Base"): t.MODEL[("FY2026", "Base")],
    }
    mt = {
        ("FY2025", "Base"): t.METRICS[("FY2025", "Base")],
        ("FY2027", "Base"): t.METRICS[("FY2026", "Base")],
    }
    out = _status(m, mt)
    assert out["Opening debt (FY2027, Base)"].status == "not checked"


def test_repayment_printed_negative_is_a_repayment():
    m = dict(t.MODEL)
    m[("FY2025", "Base")] = ("1,000", "300", "5,000 / 400", "0", "(200)", "350", "4,800 / 500")
    # 5,000 + 0 - 200 = 4,800
    assert _status(m)["Closing debt (FY2025, Base)"].status == "agreed"


def test_issuance_printed_negative_is_read_by_magnitude():
    m = dict(t.MODEL)
    m[("FY2026", "Base")] = ("1,100", "350", "4,800 / 500", "(100)", "300", "330", "4,600 / 650")
    # 4,800 + 100 - 300 = 4,600
    assert _status(m)["Closing debt (FY2026, Base)"].status == "agreed"
