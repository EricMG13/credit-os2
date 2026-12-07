"""Math, windowing, entity grounding, and fusion tests for deploy_workflow.intel."""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from deploy_workflow.intel import fusion as f
from deploy_workflow.intel import grounding as g
from deploy_workflow.intel import windows as w


def test_windows_calendar_utc_bounds_and_presets() -> None:
    assert w.subtract_calendar_months(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert w.subtract_calendar_months(date(2024, 2, 29), 12) == date(2023, 2, 28)
    win = w.resolve_window("1M", date(2026, 3, 31))
    assert (win.from_date, win.to_date) == (date(2026, 2, 28), date(2026, 3, 31))
    assert w.in_window(datetime(2026, 3, 31, 23, 59, 59, 999999, tzinfo=UTC), win)
    assert not w.in_window(datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC), win)
    with pytest.raises(ValueError):
        w.in_window(datetime(2026, 3, 31, 12, 0), win)
    r_ok = w.resolve_window("since_prior_run", date(2026, 12, 1), prior_as_of=date(2026, 11, 1))
    assert r_ok.from_date == date(2026, 11, 2)
    assert w.resolve_window("since_prior_run", date(2026, 12, 1)).disclosure is not None
    assert w.resolve_window("YTD", date(2026, 5, 1)).from_date == date(2026, 1, 1)
    assert w.market_baseline_date(date(2026, 5, 1), "YTD") == date(2025, 12, 31)


@given(day=st.dates(date(1950, 1, 1), date(2050, 12, 31)), months=st.integers(0, 60))
def test_windows_hypothesis_clamping(day: date, months: int) -> None:
    out = w.subtract_calendar_months(day, months)
    assert out <= day and out.day <= day.day
    win = w.DateWindow(out, day, "test")
    st_u, end_u = w.utc_bounds(win)
    assert w.in_window(end_u - timedelta(microseconds=1), win) and not w.in_window(end_u, win)
    assert w.in_window(st_u, win)


def test_grounding_identifiers_and_boundaries() -> None:
    al, bl, tk = ("Northbridge",), ("NBH BV",), ("NBH",)
    ent = g.IssuerEntity(
        "nbh", "Northbridge Holdings Ltd", al, bl, tk, "0001234567", ("BL1234567",)
    )
    txt = "Northbridge Holdings Ltd aka Northbridge ($NBH nbh) CIK 1234567 BL1234567 NBH BV"
    got = {(m.matched_field, m.matched_value) for m in g.match_entities(txt, (ent,))}
    assert len(got) == 6 and ("cik", "0001234567") in got and ("tickers", "NBH") in got

    ent2 = g.IssuerEntity("t1", "Acme Corp", tickers=("TICKER",), cik="0001234567")
    noise = (
        "FOO_BAR X_TICKER_Y $$TICKER FOO$TICKER REF0001234567X ABC0001234567 0001234567_X"
        " éTICKERé é0001234567é"
    )
    assert g.match_entities(noise, (ent2,)) == ()
    assert g.match_entities("éTICKERé é0001234567é", (ent2,)) == ()
    hits = g.match_entities("Watch $TICKER and CIK: 1234567 or 0001234567", (ent2,))
    assert {(m.matched_field, m.matched_value) for m in hits} == {
        ("tickers", "TICKER"),
        ("cik", "0001234567"),
    }

    ent3 = g.IssuerEntity(
        "c1", "Caf\u00e9 Corp", aliases=("L'Ore\u0301al",), tickers=("NBH",), cik="1234567"
    )
    nfd_hits = g.match_entities("Cafe\u0301 Corp and L'Or\u00e9al update", (ent3,))
    assert {(m.matched_field, m.matched_value) for m in nfd_hits} == {
        ("canonical_name", "Caf\u00e9 Corp"),
        ("aliases", "L'Ore\u0301al"),
    }
    cm = "NBH\u0301 x\u0301NBH $NBH\u0301 0001234567\u0301 x\u03010001234567 CIK 1234567\u0301"
    assert g.match_entities(cm, (ent3,)) == ()


def test_fusion_worked_rrf_oracle_and_syndication() -> None:
    t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    fi, lh, cr = f.FusionItem, f.LaneHit, f.Corroborator
    lb, cb = (lh("vendor_email", 1), lh("news", 1)), (cr("B2", "reuters", "Different merger"),)
    lc, cc = (lh("news", 2), lh("web_search", 1)), (cr("C2", "news_b", "NBH note"),)
    ib = fi("B", "NBH M&A deal", "m_and_a", "vendor", t, lb, cb)
    id_ = fi("D", "S&P downgrade", "rating_action", "sp", t, (lh("ratings", 1),))
    ia = fi("A", "8-K filed", "official_filing", "sec", t, (lh("filing", 1),))
    ic = fi("C", "NBH note", "commentary", "news_a", t, lc, cc)
    out = f.fuse_items((ic, ia, id_, ib))
    exp = [("B", "0.041311", "solid"), ("D", "0.031967", "solid"), ("A", "0.028689", "solid")]
    assert [(x.item_key, x.score, x.confidence) for x in out.items] == [
        *[(k, Decimal(sc), cf) for k, sc, cf in exp],
        ("C", Decimal("0.023406"), "not_solid"),
    ]
    assert not out.nothing_solid and out.closest_weak_item is None
    weak = f.fuse_items((ic,))
    assert weak.nothing_solid and weak.closest_weak_item == "C"
    assert len(f.fuse_items((ic, ia, id_, ib), apply_mmr=True, limit=2).items) == 2


def test_fusion_unicode_syndicated_titles_are_one_source() -> None:
    t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    title = "債券格付け発表"
    item = f.FusionItem(
        "source-a",
        title,
        "commentary",
        "publisher-a",
        t,
        (f.LaneHit("news", 2), f.LaneHit("web_search", 1)),
        (f.Corroborator("source-b", "publisher-b", title),),
    )

    scored = f.score_item(item)
    assert (scored.score, scored.confidence, scored.independent_corroborators) == (
        Decimal("0.023406"),
        "not_solid",
        1,
    )
    assert f.title_jaccard("Caf\u00e9 lender update", "Cafe\u0301 lender update") == Decimal(1)


def test_fusion_confidence_floor_before_limit() -> None:
    t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    fi, lh = f.FusionItem, f.LaneHit
    w1 = fi("W1", "Rumor one", "commentary", "a", t, (lh("regulator", 1), lh("ratings", 1)))
    w2 = fi("W2", "Rumor two", "commentary", "b", t, (lh("filing", 1), lh("vendor_email", 1)))
    s3 = fi("S3", "Rating downgrade", "rating_action", "c", t, (lh("web_search", 5),))
    out = f.fuse_items((w1, w2, s3), limit=2)
    assert [x.item_key for x in out.items] == ["W1", "W2"]
    assert not out.nothing_solid and out.closest_weak_item is None
    out_zero = f.fuse_items((w1, w2), limit=0)
    assert out_zero.items == () and out_zero.nothing_solid and out_zero.closest_weak_item == "W1"
    empty = f.fuse_items(())
    assert empty.nothing_solid and empty.closest_weak_item is None


def test_fusion_rejects_duplicate_and_invalid_lanes() -> None:
    t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    fi, lh = f.FusionItem, f.LaneHit
    dup = fi("X", "Dup lane", "commentary", "a", t, (lh("news", 1), lh("news", 2)))
    with pytest.raises(ValueError):
        f.score_item(dup)
    with pytest.raises(ValueError):
        f.score_item(fi("X", "Bad rank", "commentary", "a", t, (lh("news", 0),)))
    with pytest.raises(ValueError):
        f.score_item(fi("X", "Bad lane", "commentary", "a", t, (lh("bogus", 1),)))
    with pytest.raises(ValueError):
        f.score_item(fi("X", "Bad cat", "bogus_cat", "a", t, (lh("news", 1),)))
    naive = fi("X", "Naive", "commentary", "a", datetime(2026, 12, 1, 10, 0), (lh("news", 1),))
    with pytest.raises(ValueError):
        f.fuse_items((naive,))


def test_fusion_permutation_invariant_and_shared_folded_into() -> None:
    t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    corrs = [
        f.Corroborator("C1", "f1", "Alpha wire story", folded_into="EXT_WIRE"),
        f.Corroborator("C2", "f2", "Completely different headline", folded_into="EXT_WIRE"),
        f.Corroborator("C3", "f3", "Third distinct angle on deal", folded_into=None),
    ]
    counts = {
        f.count_independent_corroborators(
            f.FusionItem("ROOT", "Root issuer filing", "commentary", "root_fam", t, (), perm)
        )
        for perm in itertools.permutations(corrs)
    }
    assert counts == {3}


def test_fusion_mmr_incremental_and_early_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    items = [
        f.FusionItem(
            f"I{i}",
            f"Issuer story topic {i}",
            "commentary",
            f"p{i}",
            t,
            (f.LaneHit("news", i + 1),),
        )
        for i in range(5)
    ]
    calls = 0
    orig = f.title_jaccard

    def tracked(a: str, b: str) -> Decimal:
        nonlocal calls
        calls += 1
        return orig(a, b)

    monkeypatch.setattr(f, "title_jaccard", tracked)
    assert len(f.fuse_items(items, apply_mmr=True, limit=1).items) == 1
    assert calls == 0
    assert len(f.fuse_items(items, apply_mmr=True, limit=0).items) == 0
    assert calls == 0
    assert len(f.fuse_items(items, apply_mmr=True, limit=2).items) == 2
    assert calls == 4
