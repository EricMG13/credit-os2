"""CP-2H headroom sign, strict reach, T2R.5/8/9 composition and scale position (P04 Q20)."""

from decimal import Decimal as D
from types import SimpleNamespace as NS
from typing import Any

import pytest

from deploy_vii.contracts import Fact
from deploy_workflow.owners import cp2h as h
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as BASIS

BOOK = lambda: h._Book("0" * 64)


def _head(cmp: Any, metric: str, thr: str, unit: Any) -> D:
    return h.headroom(comparison=cmp, metric=D(metric), threshold=D(thr), unit_class=unit)


def test_headroom_sign_and_percentage_points() -> None:
    assert _head("Above", "4.00", "5.50", "multiple") == D("1.50")
    assert _head("Below", "3.50", "2.00", "multiple") == D("1.50")
    assert _head("Above", "6", "5.5", "multiple") == D("-0.5")
    assert _head("Below", "0.12", "0.10", "percent") == D("2.00")


def test_reached_is_strict() -> None:
    for cmp, metric, reached in (
        ("Above", "5.5", 0),
        ("Below", "5.5", 0),
        ("Above", "5.6", 1),
        ("Below", "5.4", 1),
    ):
        assert h.is_reached(comparison=cmp, metric=D(metric), threshold=D("5.5")) is bool(reached)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("case", "heads", "tight", "year"),
    [
        (
            ("Total debt to EBITDA", "Above", "5.5", "4.00", "4.50", "4.10"),
            ("1.50", "1.00", "1.40"),
            "1.00",
            "FY2027",
        ),
        (
            ("Free cash flow to total debt", "Below", "0.10", "0.12", "0.13", "0.115"),
            ("2.00", "3.00", "1.50"),
            "1.50",
            "FY2028",
        ),
    ],
)
def test_forward_tightest(case: Any, heads: Any, tight: str, year: str) -> None:
    metric, cmp, thr, *values = case
    known = h.METRICS[metric]
    unit = "PERCENT" if known.unit_class == "percent" else "MULTIPLE"
    facts = {
        r: Fact(fact_id=f"T2H.6.{r}.{known.field}", label="m", amount=D(v), unit=unit, period="F")
        for r, v in zip(h.CASE_ROWS["base"], values, strict=True)
    }
    up = NS(cp2g=NS(fact=lambda row, _f: facts[row]), basis=BASIS)
    term = h.TriggerTerm("Alder", "Downgrade", metric, cmp, "t", D(thr), "l")
    b = BOOK()
    b.number(("T2R.3", "t01", "threshold"), "T", D(1), "multiple", "f", period="p", source=True)
    out = h._forward(b, up, h._Test("t01", term, known), "base")  # type: ignore[arg-type]
    assert out.headroom == tuple(D(x) for x in heads)
    assert b.by_id["T2R.5.t01_base.tightest"].fact.amount == D(tight)
    assert b.by_id["T2R.5.t01_base.tightest_year"].fact.text == year


@pytest.mark.parametrize(
    ("pos", "outlooks", "notches", "lower", "outlook"),
    [
        ((3, 7), ("Stable", "stable "), 4, "Brook", "Same"),
        ((7, 3), ("Stable", "Negative"), 4, "Alder", "Different"),
    ],
)
def test_divergence(pos: Any, outlooks: Any, notches: int, lower: str, outlook: str) -> None:
    reg = tuple(
        h.RegisterRow(n, "Senior", "X", o, "2025-01-01", p, "l", "s")
        for n, p, o in zip(("Alder", "Brook"), pos, outlooks, strict=True)
    )
    b, ids = BOOK(), {"Alder": "r1", "Brook": "r2"}
    for r in reg:
        i = ids[r.agency]
        b.text(("T2R.2", i, "agency"), "A", r.agency)
        b.text(("T2R.2", i, "outlook"), "O", r.outlook)
        b.number(
            ("T2R.2", i, "position"), "P", D(r.position or 0), "n", "f", period="p", source=True
        )
    assert h._divergence(b, h.RatingsSource(reg, (), "January 5, 2025", "x"), ids) == ["p01"]
    assert b.by_id["T2R.8.p01.notches"].fact.amount == D(notches)
    assert b.by_id["T2R.8.p01.lower_rated"].fact.text == lower
    assert b.by_id["T2R.8.p01.outlook_match"].fact.text == outlook


def test_summary_counts() -> None:
    y, nr, nc = BASIS.year_labels, BASIS.not_reached_text, h.NOT_CALCULABLE
    dirs = ("Downgrade", "Upgrade", "Downgrade", "Downgrade")
    bases, downs = (y[1], y[0], y[2], nr), (y[0], nc, nr, nc)
    b, tests, outcomes = BOOK(), [], {}
    for row, direction, first_base, first_down in zip(
        ("t01", "t02", "t03", "t04"), dirs, bases, downs, strict=True
    ):
        term = h.TriggerTerm("A", direction, "Total debt to EBITDA", "Above", "t", D(5), "l")  # type: ignore[arg-type]
        tests.append(h._Test(row, term, h.METRICS[term.metric]))
        b.text(("T2R.3", row, "direction"), "D", direction)
        for case in h.CASES:
            b.text(("T2R.6", row, f"{case}_first"), "F", "x")
        base, down = (h.CaseOutcome((None,) * 3, (None,) * 3, f) for f in (first_base, first_down))
        outcomes[row] = h.TriggerOutcome(row, None, None, base, down)
    h._summary(b, tests, outcomes, BASIS)
    keys = ("triggers", "downgrade_base", "downgrade_down", "upgrade_base", "upgrade_down")
    keys += ("not_calculable_base", "not_calculable_down")
    want = dict(zip(keys, (4, 2, 1, 1, 0, 0, 2), strict=True))
    got = {k: b.by_id[f"T2R.9.total.{k}"].fact.amount for k in want}
    assert got == {k: D(v) for k, v in want.items()}


def test_scale_position_per_agency() -> None:
    row = "Senior  {}  Stable  2025-01-01"
    reg = f"Alder Ratings  {row.format('BBB')}\nBrook Credit  {row.format('Aa')}"
    terms = "Alder Ratings  Downgrade  Total debt to EBITDA  Above  5.50x"
    pages = [
        f"Published January 5, 2025.\n{h.REGISTER_HEADER}\n{reg}",
        f"{h.SCALE_HEADER}\n1  AAA  Aaa\n2  AA  Aa\n3  A  A\n4  BBB  Baa",
        f"Published January 5, 2025.\n{h.TERMS_HEADER}\n{terms}",
    ]
    assert [r.position for r in h.parse_ratings(pages).register] == [4, 2]


def test_migration_view_and_confidence_cells() -> None:
    b = BOOK()
    b.text(("T2R.2", "r1", "agency"), "A", "Alder")
    view = NS(agency="Alder", view="Downgrade risk", confidence="Medium")
    h._migration(b, [view], {"Alder": "r1"})  # type: ignore[arg-type]
    assert b.by_id["T2R.7.a01.agency"].fact.text == "Alder"
    assert b.by_id["T2R.7.a01.view"].fact.text == "Downgrade risk"
    assert b.by_id["T2R.7.a01.confidence"].fact.text == "Medium"
