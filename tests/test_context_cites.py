"""Causal & parity tests for unified `deploy_vii.context_cites` (Slice 5C-1 / M-04)."""

import hashlib
import json
from datetime import date, timedelta
from typing import Any

import pytest

import deploy_workflow.context_cites as wf
from deploy_vii import context as ctx
from deploy_vii import context_cites as cc
from deploy_vii import cp3_relative_value as rv
from deploy_vii.contracts import Run, Source, Span
from deploy_vii.preparation import PreparedPack

_AS_OF, _FAC = date(2026, 6, 30), frozenset({"TLB", "SSN"})
_RUN = Run(run_id="r1", issuer_id="acme", issuer_name="Acme", as_of=_AS_OF, case_kind="synthetic")
_G = "cannot be cited as one unique span; not used"
_GAP = "Gap (Medium): context quote row {} for facility TLB " + _G
_QB, _QA, _DT = "quotes[0].bid", "quotes[0].ask", "deal_terms[0].talk_spread_bps_"
_RR = "ratings[0].rating"
_HDR = '{"schema":"context/1","identity":{"issuer_id":"acme","issuer_name":"Acme"},'
_BASE = (
    _HDR + '"quotes":[{"facility_id":"TLB","kind":"observed","bid":"98.50","ask":"99.00",'
    '"price":"","yield_pct":"","spread_bps":"","as_of":"2026-06-25","provider":"Dealer A"}],'
    '"deal_terms":[{"facility_id":"SSN","talk_spread_bps_low":"425","talk_spread_bps_high":"450",'
    '"talk_oid_low":"","talk_oid_high":"","as_of":"2026-06-25","provider":"Arranger"}],'
    '"ratings":[{"scope":"facility","facility_id":"TLB","agency":"Moody\'s","rating":"B1",'
    '"outlook":"Stable","as_of":"2026-06-25"}]}'
)


def _src(t: str, m: str = "text/plain", sha: str | None = "auto", sp: Any = ()) -> Source:
    spans = sp or tuple(Span(locator=f"line:{i}", text=s) for i, s in enumerate(t.split("\n"), 1))
    dig = hashlib.sha256(t.encode("utf-8")).hexdigest() if sha == "auto" else sha
    kw: dict[str, Any] = {"source_id": "context", "name": "context.json", "status": "ready"}
    kw |= {"sha256": dig, "media_type": m, "spans": spans, "extraction_status": "complete"}
    return (Source.model_construct if dig is None else Source)(**kw)


def _ev(x: str | Source) -> rv.ContextEvidence:
    src = _src(x) if isinstance(x, str) else x
    cls = PreparedPack.model_construct if src.sha256 is None else PreparedPack
    return rv.context_evidence(cls(run=_RUN, sources=(src,)), _FAC)


def _j(qd: str = "2026-06-25", deals: bool = True) -> str:
    d: dict[str, Any] = json.loads(_BASE.replace("2026-06-25", qd))
    return json.dumps(d if deals else d | {"deal_terms": []}, indent=2)


def _refused(src: Source, n: int) -> rv.ContextEvidence:
    assert (cc.cite(src, _QB), cc.cite_all(src, (_QB, _QA))) == (None, None)
    ev = _ev(src)
    assert not ev.issues and not ev.rows and len(ev.gaps) == n
    return ev


def test_parity_and_edge_cases() -> None:
    assert wf is cc and set(cc.CITED_ARRAYS) == {"quotes", "deal_terms", "ratings"}
    assert all(hasattr(cc, name) for name in wf.__all__)
    assert rv.CONTEXT_SOURCE == ctx.CONTEXT_SOURCE_ID and rv.CONTEXT_SCHEMA == ctx.SCHEMA
    assert rv.CONTEXT_NUM == ctx.NUM and rv.STALE_DAYS == cc.STALE_DAYS and rv._Member is cc._Member
    assert rv.UNREADABLE == cc.UNREADABLE == "context source unreadable: "
    text = _j()
    src, offs = _src(text), cc.value_offsets(text)
    assert rv._value_offsets(text) == cc.value_offsets(text, ("quotes", "deal_terms"))
    assert _RR in offs and _RR not in rv._value_offsets(text)
    assert text.startswith('"98.50"', offs[_QB]) and text.startswith('"99.00"', offs[_QA])
    assert text.startswith('"425"', offs[f"{_DT}low"]) and text.startswith('"B1"', offs[_RR])
    qc, dc = cc.cite_all(src, (_QB, _QA)), cc.cite_all(src, (f"{_DT}low", f"{_DT}high"))
    rc = cc.cite(src, _RR)
    assert qc is not None and dc is not None and rc is not None and rc.quote == '"rating": "B1"'
    assert qc[0].locator == f"line:{text[: offs[_QB]].count('\n') + 1}"
    assert qc[0].quote == '"bid": "98.50"'
    assert not (ev := _ev(src)).issues and not ev.gaps and len(ev.rows) == 2
    assert ev.rows[0].citations == qc and ev.rows[1].citations == dc
    p = json.loads(_BASE)
    ql, dl = json.dumps(p["quotes"][0]), json.dumps(p["deal_terms"][0])
    c_src = _src(f'{_HDR}\n  "quotes": [\n    {ql}\n  ],\n  "deal_terms": [\n    {dl}\n  ]\n}}')
    bc, ac = cc.cite(c_src, _QB), cc.cite(c_src, _QA)
    assert bc is not None and ac is not None and bc.locator == "line:3"
    assert bc.quote.startswith('{"facility_id": "TLB"') and bc.quote.endswith('"bid": "98.50"')
    assert ac.quote.endswith('"ask": "99.00"')
    assert not (c_ev := _ev(c_src)).issues and not c_ev.gaps and c_ev.rows[0].citations == (bc, ac)
    dup = _src(f'{_HDR}\n  "quotes": [{ql}, {ql}],\n  "deal_terms": []\n}}')
    assert _refused(dup, 2).gaps == (_GAP.format(1), _GAP.format(2))
    esc = _j(deals=False).replace('"98.50"', r'"9\u0038.50"')
    assert _refused(_src(esc), 1).gaps == (_GAP.format(1),)
    assert cc.cite(_src(esc.replace('"Dealer A"', r'"Dealer \"A\""')), "quotes[0].provider") is None
    assert all(_G in g for g in _refused(_src(_j(), sha=None), 2).gaps)
    assert _ev(_j((_AS_OF - timedelta(days=cc.STALE_DAYS)).isoformat())).rows[0].stale is None
    row = _ev(_j((_AS_OF - timedelta(days=cc.STALE_DAYS + 1)).isoformat())).rows[0]
    assert row.stale is not None and row.stale.startswith("Stale quote:")
    assert f"(limit {cc.STALE_DAYS})" in row.stale and row.stale in row.limitation


def test_refusal_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    base, mt, sp = _j(), "application/json", (Span(locator="line:1", text="{\n}"),)
    m1 = "not valid JSON (Unexpected UTF-8 BOM (decode using utf-8-sig) at line 1)"
    for src, match, issue in (
        (_src("\ufeff" + base), "Unexpected UTF-8 BOM", m1),
        (_src(base, mt), "not text/plain", f"media type is {mt}, not text/plain"),
        (_src(base, sp=sp), "more than one line", "a span holds more than one line"),
    ):
        with pytest.raises(cc.ContextTextError, match=match):
            cc.context_text(src)
        assert _ev(src).issues == (f"{cc.UNREADABLE}{issue}",)

    def _walk_err(bad: str, match: str) -> None:
        for fn in (cc.value_offsets, rv._value_offsets):
            with pytest.raises(cc.ContextTextError, match=match):
                fn(bad)

    for bad, match in (
        (_BASE.replace('"bid":"98.50"', '"bid":"98.50","bid":"99.00"'), "duplicate member"),
        (_BASE.replace('"deal_terms":[', '"quotes":[],"deal_terms":['), "appears more than once"),
        (_BASE.replace('"Dealer A"', '"Dealer A",'), "trailing comma"),
        (_BASE + " trailing", "text after the top-level object"),
    ):
        _walk_err(bad, match)
        assert (ev := _ev(bad)).issues and all(i.startswith(cc.UNREADABLE) for i in ev.issues)

    def _boom(*_a: object, **_k: object) -> tuple[object, int]:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(cc, "_DECODER", type("_D", (), {"raw_decode": _boom})())
    _walk_err(base, "nesting is too deep")
    msg = "cannot locate the figures (not valid JSON (nesting is too deep))"
    assert _ev(base).issues == (f"{cc.UNREADABLE}{msg}",)
    monkeypatch.setattr(rv.json, "loads", _boom)
    msg2 = "not valid JSON (maximum recursion depth exceeded)"
    assert _ev(base).issues == (f"{cc.UNREADABLE}{msg2}",)
