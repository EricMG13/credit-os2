import logging

import library_fixtures as lf
import pytest
from test_qa_s7_recommendation_review import AS_OF, LOGGER, _handoffs

from deploy_workflow import http_base
from deploy_workflow import recommendation_review as rr
from deploy_workflow.inbox.layout import Layout
from react_frontend import REPORT_FOLDER, deliverables

FOLDER = "northbridge-2026-03-31-credit_snapshot"
LIQ, MAT = "Liquidity", "Maturity profile"
FIGURES = ("Liquidity scored 2 of 5", "11 months to empty, from the Liquidity module")
UNDATED, AGGREGATE = "Not supplied: no single date", "Not supplied: aggregate only"
EARLY, END, OUT = "2027-09-30", "2028-03-31", "2031-03-31"


def _check(result, caplog, skipped=(), hit=None):
    assert result.label == ("proposed · to review" if hit else "proposed")
    assert (result.ran, result.not_run) == (not skipped, skipped)
    records = [r for r in caplog.records if r.name == LOGGER]
    assert [r.levelno for r in records] == ([logging.WARNING] if skipped else [])
    assert all(name in records[0].getMessage() for name in skipped)


@pytest.mark.parametrize(
    ("runway", "level", "want"),
    [("11 months", 2, "11 months"), ("11.99", 2, "11.99 months"), ("1", 1, "1 month")]
    + [(s, 2, "") for s in ("12 months", "Not Calculable")]
    + [("11", 3, ""), ("?", "Not scored", "")]
    + [(s, 2, None) for s in ("[Insufficient Information]", "Not supplied: gap", "<12", "~11", "")],
)
def test_runway(runway, level, want, caplog):
    result = rr.review(_handoffs(runway=runway, liquidity=level), AS_OF)
    _check(result, caplog, (LIQ,) if want is None else (), LIQ if want else None)
    if want:
        (hit,) = result.contradictions
        description = f"{want} to empty, from the Liquidity module"
        assert hit.figures == (f"Liquidity scored {level} of 5", description)


def _term(amount, due, name="Term Loan B"):
    return f"Term Loan B | 9,000.0 | GBP | m | {OUT}", f"{name} | {amount} | GBP | m | {due}"


def _wall(want, swap=("", ""), near="1,000.0", late="2,000.0", **options):
    return pytest.param(want, swap, {"near": near, "late": late, **options})


MIXED = (f"2,000.0 | GBP | m | {EARLY}", f"2,000,001 | GBP | k | {EARLY}")
MEMO = _term("98.0", "2027-12-31", "Current portion, memo only")


@pytest.mark.parametrize(
    ("want", "swap", "options"),
    [
        _wall(None, _term("9,000.0", UNDATED)),
        _wall("", _term("500.0", UNDATED)),
        _wall(None, _term("600.0", UNDATED)),
        _wall("4,000.0 GBP m", _term(AGGREGATE, "Within FY2027"), "1,500.0", "2,500.0"),
        _wall("", _term("9,000.0", "2029-08-24 to 2032-01-19")),
        _wall(None, MEMO, "3,500.0", "0"),
        _wall(None, _term("-60", ""), "3,600.0", "0"),
        _wall(None, _term("(60)", ""), "3,600.0", "0"),
        _wall(None, _term("3,000.0", EARLY, "Total 2027"), "3,000.0", "0"),
        _wall(None, _term("1,500.0", "2026-02-15"), "2,500.0", "0"),
        _wall(None, _term("", EARLY)),
        _wall(None, _term("3,600.0 USD m", EARLY)),
        _wall(None, _term("600.0", f"{END} to {OUT}")),
        _wall("", ("202", "203")),
        _wall("", near="1,550.1"),
        _wall("6,000.0 GBP m", (EARLY, f"{AS_OF} to {END}"), "4,000.0"),
        _wall("4,000.0 GBP m", (EARLY, "2025-01-01"), late="4,000.0"),
        _wall("4,000.0 GBP m", near="0", late="4,000.0", late_date="2028-01-31", jan=True),
        _wall(None, ("| GBP | m | 2027", "| USD | m | 2027"), "1,500", "2,500"),
        _wall("4,000 GBP m", ("Maturity Date", "Maturity date"), "1,500", "2,500"),
        _wall("4,000.0 GBP m", near="2,000.0", unit="GBP bn", liq="3.5501"),
        _wall("", unit="GBP bn", liq="3.5501"),
        _wall("4,000.0 USD m", ("GBP | m", "USD | million"), "2,000.0", unit="US$m", level=2),
        _wall(None, near="2,000.0", unit="US$m"),
        _wall("", near="2,000.0", level=3),
        _wall("4,000.001 GBP m", MIXED, "2,000.0"),
    ],
)
def test_maturity(want, swap, options, caplog):
    level, unit = options.get("level", 1), options.get("unit", "GBP m")
    h = _handoffs(maturity=level, **options)
    h["CP-2D"] = h["CP-2D"].replace("GBP m", unit)
    h["CP-3C"] = h["CP-3C"].replace(*swap)
    as_of = AS_OF.replace(month=1) if options.get("jan") else AS_OF
    result = rr.review(h, as_of)
    _check(result, caplog, (MAT,) if want is None else (), MAT if want else None)
    if want:
        (hit,) = result.contradictions
        amount = options.get("liq", "3,550.1")
        score = f"Maturity profile scored {level} of 5; debt due within 24 months {want}"
        available = f"Beginning accessible liquidity {amount} {unit}, from the Liquidity module"
        assert hit.figures == (f"{score}, from the Refinancing & LME module", available)
    if want is None and swap[0].startswith("Term Loan B"):
        assert swap[1].split(" | ")[0] in result.reason


@pytest.mark.parametrize("handoffs", [{}, _handoffs() | {"CP-2": ""}])
def test_missing(handoffs, caplog):
    _check(rr.review(handoffs, AS_OF), caplog, (LIQ, MAT))


@pytest.mark.parametrize("damage", ["handoff", "as-of", None])
def test_pinned_route(tmp_path, damage, caplog):
    h = _handoffs(runway="11", maturity=1, near="3,600.0", late="0")
    h["CP-3C"] = h["CP-3C"].replace(*_term("-60", f"{END} to 2028-04-30"))
    run = lf.make_run(tmp_path / "_engine", FOLDER, as_of=str(AS_OF), modules=tuple(h), answers=h)
    if damage == "handoff":
        next(run.glob("requests/CP-3C/*/*.response.md")).write_text("changed")
    elif damage == "as-of":
        lf.rewrite_manifest(run, lambda m: m["run"].update(as_of=None))
    if damage:
        _check(rr.review_run(run), caplog, (LIQ, MAT))
        return
    path = f"/connected/deliverables/{FOLDER}/recommendation-review.json"
    args = (deliverables.REVIEW.fullmatch(path), Layout(tmp_path), REPORT_FOLDER)
    snapshot = {"workspace": {"runs": {"one": {"folder": FOLDER}}}}
    with pytest.raises(http_base.Reply) as refused:
        deliverables.review_reply(*args, None)
    assert refused.value.status == 404
    next(run.glob("deliveries/*/view.json")).unlink()
    reply = deliverables.review_reply(*args, snapshot)
    assert reply.status == 200 and reply.body == {
        "label": "proposed · to review",
        "ran": False,
        "not_run": [MAT],
        "contradictions": [{"factor": LIQ, "level": 2, "figures": list(FIGURES)}],
    }
