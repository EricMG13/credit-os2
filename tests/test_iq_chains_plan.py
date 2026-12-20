from __future__ import annotations

import ast
import decimal
import json
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.iq import chains_plan as cp

_D = Decimal
_ROOT = Path(__file__).resolve().parents[1]
_MONEY_KEYS = frozenset({"usd", "holdUsd", "limitUsd", "settledUsd", "balanceUsd", "priceUsd"})
_SC, _PC = cp.ChainSpec, cp.plan_chain
_EQ, _S2 = ("earnings-quality",), ("earnings-quality", "doubt-check")
_TP = ("example-p", "example-q")


class _SubDec(Decimal):
    pass


class _EvilStr(str):
    pass


class _FakeLenList(list[str]):
    def __len__(self) -> int:
        return 1

    def __bool__(self) -> bool:
        return True


def _no_money(payload: dict[str, object]) -> None:
    raw = json.dumps(payload)
    assert "$" not in raw and "USD" not in raw and not any(k in raw for k in _MONEY_KEYS)


def _rk(p: cp.PlannedChain) -> cp.PlannedChain:
    key = cp._plan_key(p.steps, p.mode, p.thesis_version_id, p.evidence_outcome)
    return p._replace(plan_key=key)


def test_hold_percent_vectors_and_bounds() -> None:
    hpt = cp.hold_percent_text
    assert hpt(_D(48), _D(100)) == "48.0%" and hpt(_D(32), _D(150)) == "21.4%"
    assert hpt(_D("17.208"), _D(100)) == "17.3%" and hpt(_D("229.44"), _D(500)) == "45.9%"
    assert hpt(_D(112), _D(100)) == "112.0%" and hpt(_D(10), None) is None
    assert hpt(_D(10), _D(0)) is None and hpt(_D(10), _D(-1)) is None
    assert hpt(_D("1e200"), _D("1e-200")) == f"1{'0' * 402}.0%"
    with pytest.raises(ValueError):
        hpt(_D(-1), _D(100))
    bads = (_D("1e201"), _D("1e1000000"), _D("1e-1000000"), _D("NaN"), _D("Infinity"))
    for bad in (*bads, _D(f"1.{'0' * 50000}1")):
        for a, b in ((bad, _D(100)), (_D(10), bad)):
            with pytest.raises(ValueError):
                hpt(a, b)
    for a, b in ((_SubDec(10), _D(100)), (_D(10), _SubDec(100)), (_D(10), _SubDec(-1))):
        with pytest.raises(TypeError):
            hpt(a, b)
    with decimal.localcontext() as ctx:
        ctx.prec = 2
        ex_p = _PC(_SC(_S2, _TP, "auto", _D("12.34"), _D("49.35")))
        assert ex_p.hold_percent == "100.1%" and ex_p.fits_budget is False


def test_plan_chain_expansion_and_input_guards() -> None:
    p = _PC(_SC(_S2, _TP, "auto", _D(12), _D(100), thesis_version_id=3))
    assert len(p.plan_key) == 64 and p.hold_percent == "48.0%" and p.fits_budget is True
    assert [s.topic_key for s in p.steps] == ["example-p", "example-q", "example-p", "example-q"]
    assert p.steps[2].depends_on == (0,) and p.steps[3].depends_on == (1,)
    assert _PC(_SC(_S2, ("example-p", "example-p", "example-q"), "auto", _D(12), _D(100), 3)) == p
    _no_money(cp.plan_to_dict(p))
    assert _PC(_SC(_EQ, ("example-p",), "auto", _D(12), None))[5:] == (None, False)
    assert _PC(_SC(_EQ, ("example-p",), "auto", _D(12), _D(0)))[5:] == (None, False)
    assert _PC(_SC(_S2, _TP, "auto", _D(28), _D(100)))[5:] == ("112.0%", False)
    for sid in ("screen-coverage", "check-numbers", "unknown"):
        with pytest.raises(ValueError):
            _PC(_SC((sid,), ("example-p",), "auto", _D(16), _D(100)))
    for bad_t in ("ex\n/evil", "ex\u2028/evil", "ex\u2029/evil"):
        with pytest.raises(ValueError):
            _PC(_SC(_EQ, (bad_t,), "auto", _D(12), _D(100)))
    gen_s, gen_t = (s for s in _EQ), (t for t in _TP)
    bad_inputs = (
        ("earnings-quality", _TP),
        (_EQ, "example-p"),
        (_EQ, b"xp"),
        (gen_s, _TP),
        (_EQ, gen_t),
    )
    for sks, tps in bad_inputs:
        with pytest.raises(TypeError):
            _PC(_SC(sks, tps, "auto", _D(12), _D(100)))
    with pytest.raises(TypeError):
        _PC(_SC(_EQ, ("example-p",), "auto", _D(12), _D(100), thesis_version_id=True))
    with pytest.raises(ValueError):
        _PC(_SC(_EQ, ("example-p",), "auto", _D(12), _D(100), thesis_version_id=0))


def test_validate_plan_and_plan_to_dict_guards() -> None:
    q = _PC(_SC(_S2, _TP, "auto", _D(12), _D(100)))
    s0, s1, s2, s3 = q.steps
    sw2 = s2._replace(topic_key=s3.topic_key, depends_on=(1,))
    sw3 = s3._replace(topic_key=s2.topic_key, depends_on=(0,))
    pt_bad = (
        s0._replace(required_points=("direction", "direction")),
        s0._replace(required_points=("direction", "call")),
        s0._replace(required_points=()),
    )
    bad_t_keys = ("ex\n/e", "ex\u2028/e", "ex\u2029/e")
    bad_v = (
        q._replace(mode="bad"),
        q._replace(evidence_outcome="bad"),
        q._replace(steps=()),
        q._replace(steps=(s0._replace(idx=1), s1, s2, s3)),
        q._replace(steps=(s0, s1, s2._replace(depends_on=()), s3)),
        _rk(q._replace(steps=(s0, s1, s2._replace(depends_on=()), s3))),
        _rk(q._replace(steps=(s0, s1, s2._replace(depends_on=(0, 0)), s3))),
        _rk(q._replace(steps=(s0, s1, sw2, sw3))),
        _rk(q._replace(steps=q.steps[:3])),
        *(_rk(q._replace(steps=(bad, s1, s2, s3))) for bad in pt_bad),
        *(_rk(q._replace(steps=(s0._replace(topic_key=t), s1, s2, s3))) for t in bad_t_keys),
        q._replace(steps=(s0._replace(step_hold_percent="$12.00"), s1, s2, s3)),
        q._replace(steps=(s0, s1._replace(step_hold_percent="$12.00"), s2, s3)),
        q._replace(hold_percent="$12.00"),
        q._replace(hold_percent="USD 12"),
        q._replace(hold_percent="12.0%\n"),
        q._replace(fits_budget="$12"),
        q._replace(plan_key="0" * 64),
        q._replace(plan_key="bad"),
    )
    for bad in bad_v:
        with pytest.raises(ValueError):
            cp._validate_plan(bad)
        with pytest.raises(ValueError):
            cp.plan_to_dict(bad)
    bad_t = (
        None,
        q._replace(steps=(s0._replace(skill_id=123), s1, s2, s3)),
        q._replace(steps=(s0._replace(required_points=(1,)), s1, s2, s3)),
        q._replace(steps=(s for s in q.steps)),
        q._replace(steps=(s0._replace(depends_on=(0 for _ in ())), s1, s2, s3)),
        q._replace(steps=(s0._replace(required_points=(p for p in ())), s1, s2, s3)),
    )
    for bad in bad_t:
        with pytest.raises(TypeError):
            cp._validate_plan(bad)
        with pytest.raises(TypeError):
            cp.plan_to_dict(bad)


def test_budget_fit_and_subclass_guards() -> None:
    q = _PC(_SC(_S2, _TP, "auto", _D(12), _D(100)))
    q_none = _PC(_SC(_S2, _TP, "auto", _D(12), None))
    q_over = _PC(_SC(_S2, _TP, "auto", _D(28), _D(100)))
    q_1001 = _PC(_SC(_S2, _TP, "auto", _D("12.34"), _D("49.35")))
    q_1000 = _PC(_SC(_S2, _TP, "auto", _D(25), _D(100)))
    q_tiny = _PC(_SC(_S2, _TP, "auto", _D("0.1"), _D(100)))
    q_huge = _PC(_SC(_S2, _TP, "auto", _D("999.9"), _D(100)))
    q_one = _PC(_SC(_EQ, ("example-p",), "auto", _D(1), _D(100)))
    s0, s1, s2, s3 = q.steps
    bad_v = (
        q_none._replace(fits_budget=True),
        q_over._replace(fits_budget=True),
        q_1001._replace(fits_budget=True),
        q._replace(fits_budget=False),
        q_1000._replace(fits_budget=False),
        q._replace(hold_percent=None, fits_budget=False),
        q_none._replace(hold_percent="48.0%"),
        q_tiny._replace(hold_percent="12.0%"),
        q_huge._replace(hold_percent="0.0%"),
        q_one._replace(hold_percent="99.0%"),
        q._replace(hold_percent="0048.0%"),
        q._replace(hold_percent="00.0%"),
        q._replace(hold_percent="9" * 500 + ".0%"),
        q._replace(steps=tuple(s._replace(step_hold_percent="012.0%") for s in q.steps)),
        q._replace(plan_key=_EvilStr(q.plan_key)),
        q._replace(mode=_EvilStr("auto")),
        q._replace(steps=(s0._replace(step_hold_percent=_EvilStr("12.0%")), s1, s2, s3)),
        q._replace(steps=(s0, s1._replace(step_hold_percent=_EvilStr("12.0%")), s2, s3)),
    )
    for bad in bad_v:
        with pytest.raises(ValueError):
            cp._validate_plan(bad)
        with pytest.raises(ValueError):
            cp.plan_to_dict(bad)
    with pytest.raises(TypeError):
        _PC(_SC(_FakeLenList(), _TP, "auto", _D(12), _D(100)))


def test_chain_and_advance_serialization() -> None:
    st = cp.ChainStep(
        "c1", 0, "earnings-quality", "example-p", (), ("direction",), "ready", 7, 9, None
    )
    ch = cp.Chain("c1", "s1", 1, "k" * 64, "auto", 3, "use_run", "ready", 2, "t1", "t2", (st,))
    drift = cp.ThesisDrift(1, 2, True, "written against version 1")
    d0 = cp.chain_to_dict(ch)
    d1 = cp.chain_to_dict(ch, drift=drift)
    assert "thesisDrift" not in d0 and d1["thesisDrift"]["pinnedN"] == 1
    assert d0["steps"][0]["skillId"] == "earnings-quality"
    _no_money(d0)
    _no_money(d1)
    a0 = cp.advance_to_dict(cp.AdvanceResult("ready", ch, None, (), None, None, None))
    a1 = cp.advance_to_dict(cp.AdvanceResult("running", ch, st, ("call",), None, 7, 9))
    assert a0["stepIdx"] is None and a1["stepIdx"] == 0 and a1["missingPoints"] == ["call"]
    _no_money(a0)
    _no_money(a1)


def test_chains_plan_ast_hygiene() -> None:
    tree = ast.parse((_ROOT / "src" / "deploy_workflow" / "iq" / "chains_plan.py").read_text())
    mods: set[str] = set()
    for node in ast.walk(tree):
        assert not isinstance(node, ast.Assert)
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.update(node.module.split("."))
    bad = {"urllib", "http", "httpx", "requests", "aiohttp", "socket", "run_start", "scheduler"}
    assert not (mods & bad)
