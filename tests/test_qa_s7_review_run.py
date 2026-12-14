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


def _total_wall(cells):
    rows = ["## T3D.2", "|Instrument|Amount|Currency|Scale|Maturity Date|", "|---|---|---|---|---|"]
    for name, entry in zip(("Term Loan A", "Term Loan B", "Term Loan B-2", "C"), cells.split(";")):
        cell, _, tag = entry.partition(" ")
        name = "Term debt, both tranches" if cell in ("3000.0", "4000.0", "3000000") else name
        when = OUT if tag == "out" else EARLY
        rows.append(f"| {name} | {cell} | GBP | {'k' if tag == 'k' else 'm'} | {when} |")
    return "\n".join(rows)


@pytest.mark.parametrize(
    ("want", "row", "swap", "options"),
    [
        _wall("3,600.0 GBP m", row=f"2,600.0 m | GBP | m | {EARLY}"),
        _wall(FOUR, "4,000.0", "(60) | GBP | m |"),
        _wall(None, "4,000.0", f"-60 | N/A | N/A | {EARLY}"),
        _wall(None, "4,000.0", f"~60 | GBP | m | {EARLY}"),
        _wall("", row="550.1 | GBP | m |", late="2,000.0"),
        _wall(None, row=f"600.0 | GBP | m | {END} to {OUT}", late="2,000.0"),
        _wall("4,000.001 GBP m", "2,000.0", f"2,000,001 | GBP | k | {EARLY}"),
        _wall(None, row=f"3,000.0 | GBP | m | 2026-04-30 / {END}"),
        _wall(None, "4,000", swap=("| GBP | m | 2027", "| USD | m | 2027")),
        _wall("4,000.0 USD m", "4,000.0", swap=("GBP | m", "USD | million"), unit="US$m"),
        _wall("4,000.0 USD m", "$4,000.0 USD", swap=("GBP | m", "USD | m"), unit="USD m"),
        _wall(None, "$4,000"),
        _wall(None, "$4,000 EUR", swap=("GBP | m", "USD | m"), unit="USD m"),
        _wall(FOUR, "4,000.0", unit="GBP m (CP-1)"),
        _wall(FOUR, "4,000.0", unit="GBP units", liq="3,550,100,000"),
        _wall("", "3,000.0", unit="GBP bn", liq="3.0"),
        _wall(None, liq="3.5501 bn"),
        _wall(None, unit="GBP"),
        _wall(None, swap=("T3D.2", "T3D.9")),
        _wall(None, swap=("\n| Term Loan A", "\n\n| Term Loan A")),
    ]
    + [_wall(FOUR, row=f"3,000.0 | GBP | m | {AS_OF}{sep}{END}") for sep in ("–", "-")]
    + [
        _wall(None, "4,000.0", f"{cell} | GBP | m | {EARLY}")
        for cell in ("4 bn", "4,000k", "£4,000.0 EST", "4,000 USD", "10 replaced in FY2027")
    ]
    + [_wall(None, "3,600.0", f"−60 | GBP | m | {when}") for when in (EARLY, "")]
    + [
        _wall(want, near, f"{gap} | GBP | m | {EARLY}")
        for gap in (
            "Not supplied: aggregate only",
            "Not supplied: FY2025 note not read",
            "N/A: FY2027 facility replaced",
            "Not calculable: FY2027 allocation unavailable",
        )
        for want, near in (("at least 4,000.0 GBP m", "4,000.0"), (None, "1,000.0"))
    ]
    + [
        _wall(None, "3,000.0", f"1000.0 | GBP | m | {EARLY}", ("Term Loan B", f"Term Loans {name}"))
        for name in ("Aggregate", "Commitments", "Subtotals", "Unutilised", "A and B (combined)")
    ]
    + [
        _wall("", row=f"9,000.0 | GBP | m | 2029-08-24{sep}2032-01-19", late="2,000.0")
        for sep in (" to ", " – ", " - ")
    ]
    + [
        _wall(want, wall=_total_wall(amounts))
        for amounts, want in (
            *((s, None) for s in ("1500.0;1500.0;3000.0", "3000.0;1500.0;1500.0")),
            ("2000.0;2000.0;4000.0", "at least 4,000.0 GBP m"),
            ("1000.0;1000.0;2000.0;1000.0", None),
            ("1500.0;1500.0;3000000 k", None),
            *((s, FOUR) for s in ("2000.0;2000.0", "2000.0;0.0;2000.0")),
            ("1500.0;1500.0;1500.0", "4,500.0 GBP m"),
            ("1500.0;1500.0 out;3000.0", None),
            ("1500.0;~60 out;1500.0;3000.0", None),
            ("1500.0;n/a;1500.0;3000.0", None),
        )
    ],
)
def test_maturity(want, row, swap, options, caplog):
    unit = options.get("unit", "GBP m")
    h = _handoffs(maturity=1, **options)
    h["CP-2D"] = h["CP-2D"].replace("GBP m", unit)
    h["CP-3C"] = options.get("wall") or h["CP-3C"].replace(TERM, row).replace(*swap)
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


_WALL_23 = "620;1240;1160;0;35;980|905;0;52;510;85;1230;1010;0;960;850;870;1090;515;705;480;555|40"
_WALL_13 = "1500;3200|1700" + ";10000" * 10


_RC4_CASES = {
    "named-subtotal": ("500;1000;1000;Subtotal=2000;Gross debt=2500", "3,550.1", "GBP", None),
    "unnamed-subtotal": ("500;1000;1000;Term loans=2000;Gross debt=2500", "3,550.1", "GBP", None),
    "nonadjacent": ("1500;Undrawn=500;1500;3000", "3,550.1", "GBP", None),
    "rounded-total": ("1500;1500;3001", "3,550.1", "GBP", None),
    "sum-without-total": ("500.0;500.0;1000.0;4000.0", "3,550.1", "GBP", "at least 5,000.0"),
    "sum-equals-largest": ("1500.0;2500.0;4000.0", "3,550.1", "GBP", "at least 4,000.0"),
    "lower-bound": ("1500.0;1500.0;3000.0", "2,900", "GBP", "at least 3,000.0"),
    "subset-cap": (";".join(["400"] * 14), "3,000", "GBP", None),
    "dollar-in-eur": ("$1,000 EUR", "3,550.1", "EUR", None),
    "23-row-breach": (_WALL_23, "4,034", "USD", "4,035"),
    "23-row-uncertain": (_WALL_23, "4,035", "USD", None),
    "23-row-clean": (_WALL_23, "4,075", "USD", ""),
    "total-includes-later": ("2000;Both=4000|2000", "3,550.1", "GBP", None),
    "facility-includes-undrawn": (
        "RCF drawn=1500;RCF undrawn=2500;RCF facility=4000",
        "3,550.1",
        "GBP",
        None,
    ),
    "keep-drawn-below-total": ("3600;Both=4600|1000", "3,550.1", "GBP", "at least 3,600"),
    "gap-prevents-summing": ("1500;Missing=;3000", "3,550.1", "GBP", None),
    "gap-with-possible-total": ("2000;Missing=;Both=4000|2000", "3,550.1", "GBP", None),
    "gap-keeps-single-drawn": ("4000;Missing=", "3,550.1", "GBP", "at least 4,000"),
    "gap-keeps-largest": ("4000;Missing=;1500", "3,550.1", "GBP", "at least 4,000"),
    "nested-possible-totals": ("500;1000;1500;1500;3000", "2,900", "GBP", None),
    "unreadable-later-amount": ("4000|~60", "3,550.1", "GBP", "4,000"),
    "13-rows-search-later": (_WALL_13, "3,000", "GBP", None),
    "14-rows-ignore-later": (_WALL_13 + ";10000", "3,000", "GBP", "4,700"),
}


@pytest.mark.parametrize(
    ("schedule", "liq", "currency", "want"), _RC4_CASES.values(), ids=_RC4_CASES
)
def test_rc4_maturity_bounds(schedule, liq, currency, want, caplog):
    wall = ["## T3D.2", "|Instrument|Amount|Currency|Scale|Maturity Date|", "|---|---|---|---|---|"]
    for cells, when in zip(schedule.split("|"), (EARLY, OUT, "")):
        for cell in cells.split(";"):
            name, sep, amount = cell.partition("=")
            if not sep:
                name, amount = f"Facility {len(wall)}", cell
            wall.append(f"| {name} | {amount} | {currency} | million | {when} |")
    h = _handoffs(maturity=1, liq=liq)
    h["CP-2D"] = h["CP-2D"].replace("GBP m", f"{currency} m")
    h["CP-3C"] = "\n".join(wall)
    figures = (
        (
            f"Maturity profile scored 1 of 5; dated debt due within 24 months "
            f"{want} {currency} m, from the Refinancing & LME module"
        ),
        f"Beginning accessible liquidity {liq} {currency} m, from the Liquidity module",
    )
    _check(rr.review(h, AS_OF), caplog, (MAT,) if want is None else (), figures if want else ())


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
