import library_fixtures as lf
import pytest
from test_qa_s7_recommendation_review import AS_OF, LOGGER, _handoffs

from deploy_workflow import http_base
from deploy_workflow import recommendation_review as rr
from deploy_workflow.inbox.layout import Layout
from react_frontend import REPORT_FOLDER, deliverables

FOLDER = "northbridge-2026-03-31-credit_snapshot"
LIQ, MAT = "Liquidity", "Maturity profile"
EARLY, END, OUT = "2027-09-30", "2028-03-31", "2031-03-31"
TERM = f"9,000.0 | GBP | m | {OUT}"
FOUR = "4,000.0 GBP m"


def _check(result, caplog, skipped=(), figures=()):
    assert result.label == ("proposed · to review" if figures else "proposed")
    assert (result.ran, result.not_run) == (not skipped, skipped)
    assert tuple(c.figures for c in result.contradictions) == ((figures,) if figures else ())
    records = [r for r in caplog.records if r.name == LOGGER]
    assert [r.levelname for r in records] == (["WARNING"] if skipped else [])
    assert all(name in records[0].getMessage() for name in skipped)


@pytest.mark.parametrize(
    ("runway", "level", "want"),
    [("11.99 months", 2, "11.99 months"), ("1", 1, "1 month"), ("?", "Not scored", "")]
    + [("Not Calculable", 2, ""), ("Not calculable: cash-burn basis not established", 2, None)]
    + [("11 | | | | |\n| Months to Empty | 18", 2, None)],
)
def test_runway(runway, level, want, caplog):
    result = rr.review(_handoffs(runway=runway, liquidity=level), AS_OF)
    figures = (f"Liquidity scored {level} of 5", f"{want} to empty, from the Liquidity module")
    _check(result, caplog, (LIQ,) if want is None else (), figures if want else ())


def _wall(want, near="1,000.0", row=TERM, swap=("", ""), **options):
    return want, row, swap, {"near": near, "late": "0", **options}


@pytest.mark.parametrize(
    ("want", "row", "swap", "options"),
    [
        _wall("3,600.0 GBP m", row=f"2,600.0 m | GBP | m | {EARLY}"),
        _wall(FOUR, "4,000.0", "−60 | GBP | m |"),
        _wall(None, "4,000.0", f"-60 | N/A | N/A | {EARLY}"),
        _wall(None, "4,000.0", f"~60 | GBP | m | {EARLY}"),
        _wall("", row="550.1 | GBP | m |", late="2,000.0"),
        _wall(None, row=f"600.0 | GBP | m | {END} to {OUT}", late="2,000.0"),
        _wall("4,000.001 GBP m", "2,000.0", f"2,000,001 | GBP | k | {EARLY}"),
        _wall(FOUR, row=f"3,000.0 | GBP | m | 2026-04-30–{END}"),
        _wall(None, row=f"3,000.0 | GBP | m | 2026-04-30 / {END}"),
        _wall(None, "4,000", swap=("| GBP | m | 2027", "| USD | m | 2027")),
        _wall("4,000.0 USD m", "4,000.0", swap=("GBP | m", "USD | million"), unit="US$m"),
        _wall(FOUR, "4,000.0", unit="GBP m (CP-1)"),
        _wall(FOUR, "4,000.0", unit="GBP units", liq="3,550,100,000"),
        _wall("", "3,000.0", unit="GBP units", liq="3,550,100,000"),
        _wall(None, liq="3.5501 bn"),
        _wall(None, unit="GBP"),
        _wall(None, swap=("T3D.2", "T3D.9")),
        _wall(None, swap=("\n| Term Loan A", "\n\n| Term Loan A")),
    ]
    + [
        _wall(None, row=f"{cell} | GBP | m | {EARLY}")
        for cell in ("4 bn", "4,000k", "£4,000.0 EST")
    ]
    + [_wall(None, "3,600.0", f"−60 | GBP | m | {when}") for when in (EARLY, "")]
    + [
        _wall(want, near, f"Not supplied: {reason} | GBP | m | {EARLY}")
        for reason in ("aggregate only", "FY2025 note not read")
        for want, near in ((FOUR, "4,000.0"), (None, "1,000.0"))
    ]
    + [
        _wall(None, "3,000.0", f"1,000.0 | GBP | m | {EARLY}", ("Term Loan B", name))
        for name in ("Term loans aggregate", "RCF Commitments", "Subtotals", "Unutilised RCF")
    ]
    + [
        _wall("", row=f"9,000.0 | GBP | m | 2029-08-24{sep}2032-01-19", late="2,000.0")
        for sep in (" to ", " – ", " - ")
    ],
)
def test_maturity(want, row, swap, options, caplog):
    unit = options.get("unit", "GBP m")
    h = _handoffs(maturity=1, **options)
    h["CP-2D"] = h["CP-2D"].replace("GBP m", unit)
    h["CP-3C"] = h["CP-3C"].replace(TERM, row).replace(*swap)
    result = rr.review(h, AS_OF)
    stated = {"US$m": "USD m", "GBP m (CP-1)": "GBP m"}.get(unit, unit)
    liquidity = f"{options.get('liq', '3,550.1')} {stated}"
    score = f"Maturity profile scored 1 of 5; dated debt due within 24 months {want}"
    figures = (
        f"{score}, from the Refinancing & LME module",
        f"Beginning accessible liquidity {liquidity}, from the Liquidity module",
    )
    _check(result, caplog, (MAT,) if want is None else (), figures if want else ())
    if "N/A | N/A" in row:
        assert result.reason == "Term Loan B: amount or unit is unreadable"


def test_missing_scorecard(caplog):
    _check(rr.review(_handoffs() | {"CP-2": ""}, AS_OF), caplog, (LIQ, MAT))


@pytest.mark.parametrize("damage", ["handoff", "digest", "run", "handoffs", "path", None])
def test_pinned_route(tmp_path, damage, caplog):
    h = _handoffs(runway="11", maturity=1, near="3,600.0", late="0")
    h["CP-3C"] = h["CP-3C"].replace(TERM, f"(60) | GBP | m | {END} to 2028-04-30")
    run = lf.make_run(tmp_path / "_engine", FOLDER, as_of=str(AS_OF), modules=tuple(h), answers=h)
    if damage == "handoff":
        next(run.glob("requests/CP-3C/*/*.response.md")).write_text("changed")
    elif damage == "digest":
        lf.rewrite_completion(run, lambda record: record.pop("delivery_manifest_sha256"))
    elif damage == "path":
        lf.rewrite_manifest(run, lambda m: m["handoffs"]["CP-3C"].pop("path"))
    elif damage:
        lf.rewrite_manifest(run, lambda m: m.update({damage: None}))
    if damage:
        _check(rr.review_run(run), caplog, (LIQ, MAT))
        return
    path = f"/connected/deliverables/{FOLDER}/recommendation-review.json"
    args = (deliverables.REVIEW.fullmatch(path), Layout(tmp_path), REPORT_FOLDER)
    with pytest.raises(http_base.Reply) as refused:
        deliverables.review_reply(*args, None)
    assert refused.value.status == 404
    next(run.glob("deliveries/*/view.json")).unlink()
    reply = deliverables.review_reply(*args, {"workspace": {"runs": {"one": {"folder": FOLDER}}}})
    figures = ["Liquidity scored 2 of 5", "11 months to empty, from the Liquidity module"]
    assert reply.status == 200 and reply.body == {
        "label": "proposed · to review",
        "ran": False,
        "not_run": [MAT],
        "contradictions": [{"factor": LIQ, "level": 2, "figures": figures}],
    }
