"""Pin and structure tests of the cp4c T4E.5 / T4E.7 / T4E.9 composers (P05 R02, refactoring).

Oracle: characterisation of the pre-refactor output (no documented oracle covers these cells).
Each figure is hand-derived from the fixture: claims c01 = 500 (CP-1 total debt), c02 = 60 (trade
payables), total claims 560; valuations v01 base FY2026 120 x 6 = 720, v02 down FY2026 90 x 5 = 450,
v03 down FY2027 95 x 2 = 190; USD MILLIONS. Scenario B: the down FY2026 EBITDA is missing.
"""

import ast
import dataclasses
import hashlib
import re
import subprocess
import sys
from pathlib import Path

from test_sweep_p05_cp4c import _claim, _ctx, _fact, _submission

from deploy_workflow.owners import cp4c as c
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as B

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src/deploy_workflow/owners/cp4c.py"
_MISSING = "Not calculable: EBITDA was not reported"
LTM, F6, F7 = B.ltm_period, "FY2026: 2026-01-01 to 2026-12-31", "FY2027: 2026-01-01 to 2026-12-31"
_C = ("c01", "c02", "equity")
_BROKE = [("c01", "Receives reorganised equity"), ("c02", "No recovery"), ("equity", "No recovery")]


def _inputs(missing_v02: bool) -> c.Cp4cInputs:
    ctx = _ctx()
    claims = (
        _claim("c01", "Term loan", "secured_debt", "cp1_total_debt"),
        _claim("c02", "Trade creditors", "unsecured_trade", "source_row", "Trade payables"),
    )
    paid = [("c01", "Paid in full"), ("c02", "Paid in full"), ("equity", "Equity retained")]
    sub = _submission(claims, [paid, _BROKE, _BROKE], ("equity", "c01", "c01"))
    if missing_v02:
        ebitda = list(ctx.cp2g.ebitda)
        old = next(e for e in ebitda if (e.case, e.year) == ("down", "FY2026"))
        miss = _fact(
            old.fact.fact_id,
            "EBITDA",
            status="missing",
            limitation=_MISSING,
            period=old.fact.period,
        )
        ebitda[ebitda.index(old)] = c.Cp2gEbitda("down", "FY2026", miss)
        ctx = dataclasses.replace(ctx, cp2g=dataclasses.replace(ctx.cp2g, ebitda=tuple(ebitda)))
        fulcrum = (
            sub.fulcrum[0],
            sub.fulcrum[1].model_copy(update={"class_ids": ()}),
            sub.fulcrum[2],
        )
        nd = sub.plan[1].model_copy(
            update={
                "treatments": tuple(c.Treatment(class_id=k, treatment="Not determined") for k in _C)
            }
        )
        sub = sub.model_copy(update={"fulcrum": fulcrum, "plan": (sub.plan[0], nd, sub.plan[2])})
    return c.Cp4cInputs(context=ctx, submission=sub)


def _cells(
    result: c.RestructuringResult,
) -> list[tuple[str, str | None, str | None, str | None, str]]:
    keep = ("T4E.5", "T4E.7", "T4E.9")
    return [
        (f.fact_id, None if f.amount is None else str(f.amount), f.unit, f.period, f.status)
        for f in (x.fact for x in result.cells)
        if f.fact_id.startswith(keep)
        and not f.fact_id.endswith(".recovery")
        and (f.unit or f.status != "known")
    ]


_NA, _KN, _MS = "not_applicable", "known", "missing"
_M = "MILLIONS"
# (cell id, amount, unit, period, status). T4E.5 vs_first_pp = (recovery - v01 recovery) x 100:
# v02 c01 (450/500 = 0.9) -> -10, c02 0 -> -100; v03 c01 (190/500 = 0.38) -> -62, c02 -> -100.
# v01 is the base (not_applicable, gap period = the LTM period, the quirk); equity has no claim.
_T5_A = [
    ("T4E.5.v01c01.vs_first_pp", None, "pp", LTM, _NA),
    ("T4E.5.v01c02.vs_first_pp", None, "pp", LTM, _NA),
    ("T4E.5.v01eq.vs_first_pp", None, "pp", F6, _NA),
    ("T4E.5.v02c01.vs_first_pp", "-10", "pp", F6, _KN),
    ("T4E.5.v02c02.vs_first_pp", "-100", "pp", F6, _KN),
    ("T4E.5.v02eq.vs_first_pp", None, "pp", F6, _NA),
    ("T4E.5.v03c01.vs_first_pp", "-62", "pp", F7, _KN),
    ("T4E.5.v03c02.vs_first_pp", "-100", "pp", F7, _KN),
    ("T4E.5.v03eq.vs_first_pp", None, "pp", F7, _NA),
]
# T4E.7 ev_cover = EV / total claims: 720/560 = 9/7; 450/560 = 0.8035714; 190/560 = 0.3392857;
# break_multiple = claims through the fulcrum / EBITDA: 500/90 = 5.5555...; 500/95 = 5.263157894...;
# v01 breaks at equity, so none is impaired (not_applicable).
_T7_A = [
    ("T4E.7.v01.ev_cover", "1.2857142857142857142857142857142857143", "MULTIPLE", F6, _KN),
    ("T4E.7.v01.break_multiple", None, "MULTIPLE", F6, _NA),
    ("T4E.7.v02.ev_cover", "0.80357142857142857142857142857142857143", "MULTIPLE", F6, _KN),
    ("T4E.7.v02.break_multiple", "5.5555555555555555555555555555555555556", "MULTIPLE", F6, _KN),
    ("T4E.7.v03.ev_cover", "0.33928571428571428571428571428571428571", "MULTIPLE", F7, _KN),
    ("T4E.7.v03.break_multiple", "5.2631578947368421052631578947368421053", "MULTIPLE", F7, _KN),
]
# T4E.9: ev 720/450/190; total claims 560; creditor distributions min(ev, claims) 560/450/190;
# equity residual ev - distributions 160/0/0; balance ev - distributions - residual 0.
_T9_A = [
    (f"T4E.9.{v}.{k}", amt, _M, per, _KN)
    for v, per, vals in (
        ("v01", F6, (720, 560, 560, 160, 0)),
        ("v02", F6, (450, 560, 450, 0, 0)),
        ("v03", F7, (190, 560, 190, 0, 0)),
    )
    for k, amt in zip(
        ("ev", "total_claims", "creditor_distributions", "equity_residual", "balance"),
        map(str, vals),
    )
]


def _ordered(t5: list, t7_t9: list) -> list:
    """T4E.5 first; then per valuation T4E.7 before T4E.9 (the module's call order)."""
    return t5 + sorted(t7_t9, key=lambda r: r[0].split(".")[2])


EXPECTED_A = _ordered(_T5_A, _T7_A + _T9_A)

# Scenario B: v02 has no EV, so every v02 figure is missing with that reason (never 0), and its
# vs_first gaps carry the LTM period (quirk); total claims stay 560; v01 and v03 are as in A.
_MS_ROWS = ("ev", "creditor_distributions", "equity_residual", "balance")
_T7_B = (
    _T7_A[:2]
    + [("T4E.7.v02.value_break", None, None, None, _MS)]
    + [(f"T4E.7.v02.{k}", None, "MULTIPLE", F6, _MS) for k in ("ev_cover", "break_multiple")]
    + _T7_A[4:]
)
_T9_B = (
    _T9_A[:5]
    + [(f"T4E.9.v02.{k}", None, _M, F6, _MS) for k in ("ev",)]
    + [("T4E.9.v02.total_claims", "560", _M, F6, _KN)]
    + [(f"T4E.9.v02.{k}", None, _M, F6, _MS) for k in _MS_ROWS[1:]]
    + _T9_A[10:]
)
_T5_B = _T5_A[:3] + [(f"T4E.5.v02{k}.vs_first_pp", None, "pp", LTM, _MS) for k in ("c01", "c02")]
EXPECTED_B = _ordered(_T5_B + _T5_A[5:], _T7_B + _T9_B)
_ORDER = {
    "T4E.5": [
        "v01c01",
        "v01c02",
        "v01eq",
        "v02c01",
        "v02c02",
        "v02eq",
        "v03c01",
        "v03c02",
        "v03eq",
    ],
    "T4E.7": ["v01", "v02", "v03"],
    "T4E.9": ["v01", "v02", "v03"],
}
# sha256 of repr(result.cells) before the refactor: a secondary guard over every other cell.
_HASH_A = "ab7fbb4d049dbab4fc94bdd1c9f9169a2fc5fd7b9bdd3b50e2afb81f4ab0ec76"
_HASH_B = "f1f8ba4f13ec8430872f57cacd807cb1c876ed766533689e51874407356a24f9"


def _check(missing: bool, expected: list, digest: str) -> None:
    result = c.compute(_inputs(missing))
    assert _cells(result) == expected
    rows = {t.table_id: [r.row_id for r in t.rows] for t in result.tables if t.table_id in _ORDER}
    assert rows == _ORDER
    assert hashlib.sha256(repr(result.cells).encode()).hexdigest() == digest


def test_t4e_cells_pinned_all_settled() -> None:
    _check(False, EXPECTED_A, _HASH_A)


def test_t4e_cells_pinned_one_ebitda_missing() -> None:
    _check(True, EXPECTED_B, _HASH_B)


_FUNCS = ("_fulcrum_and_totals", "_allocation", "_t4e7_row", "_t4e9_row", "_vs_first")


def test_composers_pass_complexity_rules() -> None:
    lines = {
        n.name: n.lineno
        for n in ast.walk(ast.parse(_SRC.read_text()))
        if isinstance(n, ast.FunctionDef) and n.name in _FUNCS
    }
    assert set(lines) == set(_FUNCS), f"missing functions: {set(_FUNCS) - set(lines)}"
    cmd = [sys.executable, "-m", "ruff", "check", "--config", "tools/ruff-gate.toml"]
    out = subprocess.run(
        [*cmd, "--output-format", "concise", str(_SRC)],
        capture_output=True,
        text=True,
        cwd=_ROOT,
        check=False,
    ).stdout
    hits = (re.match(r".+?:(\d+):\d+: (PLR09\d\d|C901) ", x) for x in out.splitlines())
    bad = [m.group(0) for m in hits if m and int(m.group(1)) in lines.values()]
    assert not bad, bad
