"""Deterministic perf-150 and perf-1000 fixture builders for Coverage benchmarks."""

import json
import threading
from collections import namedtuple
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal as D
from functools import reduce
from pathlib import Path
from typing import Any

from account_fixtures import make_account
from test_coverage_http_answer_key import _Client

from deploy_workflow import http_base
from deploy_workflow.accounts import sessions, store, watchlists
from deploy_workflow.inbox.layout import Layout
from react_frontend import Server, _AppRoutes, _handler
from react_frontend.auth_routes import AuthRoutes
from react_frontend.coverage_engine import authz, service, snapshot_store
from react_frontend.market import Desk

_CFG = json.loads(
    '{"s":["Communications","Healthcare","Technology","Industrials","Energy","Consumer","Financials",'
    '"Utilities"],"o":[["Stable"],["Positive"],["Negative"],["Watch negative"],[]],"r":["Strong OW"'
    ',"OW","Neutral","UW","Strong UW"],"g":[[1,"AAA","Aaa","BBB and above"],[4,"AA-","Aa3","BBB and'
    ' above"],[7,"A-","A3","BBB and above"],[10,"BBB-","Baa3","BBB and above"],[12,"BB","Ba2","BB"'
    '],[15,"B","B2","B"],[18,"CCC","Caa2","CCC and below"],[21,"C","Ca","CCC and below"],[23,"D",'
    '"C","CCC and below"],[null,"NR","NR","NR"]],"q":[["net_debt_to_ebitda","x","multiple","3.20"'
    '],["gross_margin","%","percent","42.00"],["ebitda_margin","%","percent","21.00"],["interest_cov'
    'er","x","multiple","3.80"],["ebitda_to_cash_interest","x","multiple","3.80"]],"v":{"Margin":'
    '"4.25","Coupon":"7.50","tenor_bucket":"3-5Y","Δ1D":"0.10","Δ1W":"0.35","ΔYTD":"1.25","oas":260,'
    '"z_spread":264,"mid_ytm":"7.15","maturity_year":2028,"bid":"98.50","Size":"500","Mid":"99.00"},'
    '"b":{"runAsOf":"2026-11-30","runState":"Delivered","assetClass":"Loan","maturity":"2028-06-30",'
    '"clearanceStatus":"Cleared","postureStatus":"Hold","creditScore":"2.80","valuationScore":"3.10"},'
    '"k":"tenant_id object_id name email given_name family_name",'
    '"p":{"field":"run.state","op":"eq","value":"Delivered"}}'
)
SERIES_PERIODS = tuple(f"F{'YQ'[m % 4 < 3]}:{2023 + m // 4}-Q{m % 4 + 1}" for m in range(3, 15))
FISCAL_PERIODS = (*SERIES_PERIODS[::2], *SERIES_PERIODS[9:])[:8]
_RATIOS = tuple((n, u, f, D(b)) for n, u, f, b in _CFG["q"])
_RV_BASE = {k: v if k == "tenor_bucket" else D(v) for k, v in _CFG["v"].items()}
_U = {f"cp1.ratio.{n}": u for n, u, _, _ in _RATIOS} | {"rv.mid_3y_dm": "bps", "rv.Δ1M": "pts"}
_ROW_BASE = _CFG["b"] | {"units": _U}


def _issuer_row(idx: int, text_pad: int = 0) -> dict[str, Any]:
    key, sec = f"iss-{idx:04d}", _CFG["s"][idx % 8]
    ccy, (rk, sp, mo, bk) = ("USD", "EUR", "GBP")[idx % 3], _CFG["g"][idx % 10]
    shift, ratios, series = D((idx % 9) - 4) * D("0.15"), {}, {}
    for p in FISCAL_PERIODS:
        k, _, q = p.partition(":")
        ratios[p] = {"cohort_key": (k, q, "consolidated", "multiple", ccy)}
        for mi, (n, u, fam, b) in enumerate(_RATIOS):
            v, ck = b + D((idx + mi) % 7) * D("0.35") + shift, (k, q, "consolidated", fam, ccy)
            orig = "stated" if n == "gross_margin" and idx % 3 == 0 else "computed"
            ratios[p][n] = {"value": v, "unit": u, "origin": orig, "cohort_key": ck}
    ep, d25 = tuple(enumerate(SERIES_PERIODS)), D("0.25")
    for n, _, _, b in _RATIOS:
        series[n] = [{"period": p, "value": b + D((idx + i) % 7) * d25} for i, p in ep]
    lt = {k: v["value"] for k, v in ratios[FISCAL_PERIODS[-1]].items() if isinstance(v, dict)}
    tab, legs = "telecoms" if idx % 2 == 0 else "industrials", []
    for t in range(1 + (idx % 3)):
        dm, kind = D(240 + (idx * 13 + t * 35) % 520), "Loan" if t == 0 else "Bond"
        tk = f"{key}:tr-{t}"
        rv = _RV_BASE | {"mid_3y_dm": dm, "Currency": ccy, "figi": f"BBG{idx:08d}{t}"}
        rv |= {"Δ1M": D(("-0.65", "0.75")[idx % 3 > 0]), "bloomberg": f"LN{idx:05d}{t}"}
        leg: dict[str, Any] = {"key": tk, "trancheKey": tk, "tab": tab, "line": idx * 3 + t + 1}
        leg |= {"tabKind": kind.lower(), "assetClass": kind, "size_currency": ccy, "composite": sp}
        leg |= {"maturity": {"text": f"202{8 + t}-06-30"}, "ratingRank": rk, "ratingBucket": bk}
        legs.append(leg | {"rv": rv})
    row = _ROW_BASE | {"key": key, "name": f"{sec[:4]} {key}", "runFolder": f"run-{idx:04d}"}
    row |= {"pathway": "full" if idx % 2 == 0 else "credit_snapshot", "runSector": sec}
    row |= {"currency": ccy, "size_currency": ccy, "ratingRank": rk, "ratingBucket": bk}
    row |= {"composite": sp, "ratingMoodys": mo, "ratingSp": sp, "ratingFitch": sp}
    row |= {"ratios": ratios, "ratingOutlookWatch": _CFG["o"][idx % 5]}
    row |= {"cp1": {"ratio": lt, "ratios": ratios, "series": series}, "tranches": legs}
    row |= {"rv": dict(legs[0]["rv"]), "finalRecommendation": _CFG["r"][idx % 5]}
    qt = "Q" * text_pad if text_pad else f"{sec} {key} stable."
    return row | {"qualitativeText": qt}


PerfFixture = namedtuple("PerfFixture", "scale service principals clients priv_wls")


@contextmanager
def open_perf_fixture(root: Path, scale: int, *, text_pad: int = 0) -> Any:
    (ad := root / "accounts").mkdir(mode=0o700, parents=True, exist_ok=True)
    wl, now, accts, toks = watchlists.WatchlistStore(ad), datetime.now(UTC), [], []
    with closing(store.open_db(ad)) as db:
        for label, role in (("A", "analyst"), ("B", "analyst"), ("Admin", "admin")):
            oid = f"perf-{label.lower()}"
            fn = "Desk" if role == "admin" else "Analyst"
            a = make_account(
                db,
                f"{fn} {label}",
                f"{oid}@e.org",
                role,
                now=now,
                tenant_id="t-perf",
                object_id=oid,
                given_name=fn,
                family_name=label,
            )
            accts.append(store.account_by_id(db, a.id))
            toks.append(sessions.mint_session(db, a.id, now=now))
    its = (["iss-0000", "iss-0001"], ["iss-0002", "iss-0003"])
    d = [{"kind": "issuers", "shared": False, "name": f"P{i}", "items": its[i]} for i in (0, 1)]
    wls = [wl.create(accts[i], d[i], now=now)["id"] for i in (0, 1)]
    desk = Desk(root, lambda: datetime.now(UTC))
    ring = snapshot_store.SnapshotRing(history_revision_fn=desk.history_revision)
    S, rf, ts = snapshot_store.SnapshotKey, desk.history_revision, "2026-12-05T12:00:00Z"
    rest = ("stand-1", (), "sig-1", ts[:13])
    kf = lambda p: S(f"lib-{scale}", ts, 1, rf(), *rest, f"wl-{p.account.id if p.account else 0}")
    meta = {"periods": SERIES_PERIODS, "rvLoaded": True}
    ub = lambda _p: meta | {"universe": [_issuer_row(i, text_pad) for i in range(scale)]}
    kw: dict[str, Any] = {"ring": ring, "key_builder": kf, "watchlist_store": wl}
    kw |= {"authorizer": authz.CoverageAuthorizer(wl), "universe_builder": ub}
    svc = service.CoverageService(**kw)
    desk.register_on_purge(svc.on_market_history_purged)
    gate = http_base.AdmissionGate(max_active=4, max_queued=16, timeout_seconds=5.0)
    htype = _handler(_AppRoutes(root, b"", {}, {}, None, None, desk, None, wl, svc, False, gate))
    htype.accounts = ad
    htype.auth_routes = AuthRoutes(ad, None, {})
    with closing(desk), closing(gate), Server(("127.0.0.1", 0), htype) as srv:
        srv.scheduler = type("_S", (), {"layout": Layout(root)})()
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            ps = (authz.Principal(accts[0], "account"), authz.Principal(accts[1], "account"))
            yield PerfFixture(scale, svc, ps, tuple(_Client(srv, t) for t in toks), tuple(wls))
        finally:
            srv.shutdown()
            th.join()


def invalid_payloads() -> dict[str, Any]:
    e = [f"iss-{i:04d}" for i in range(21)]
    deep = reduce(lambda d, _: {"op": "and", "children": [d]}, range(5), _CFG["p"])
    wide = {"op": "and", "children": [_CFG["p"]] * 33}
    base = {"entities": e[:1], "metrics": ["net_debt_to_ebitda"], "periods": list(SERIES_PERIODS)}
    periods = [f"FQ:20{10 + i // 4}-Q{1 + i % 4}" for i in range(41)]
    series = {"entities": e, "metrics": list("0123456"), "periods": periods}
    pages = {"page_201": (0, 201), "unsafe_integer": (1 << 53, 50)}
    out = {k: {"page": {"offset": offset, "limit": limit}} for k, (offset, limit) in pages.items()}
    out |= {"ast_depth": {"filter": deep}, "predicates_33": {"filter": wide}}
    out |= {"search_201": {"search": "x" * 201}, "compare_7": {"ids": e[:7]}}
    return out | {f"series_{k}_{len(v)}": base | {k: v} for k, v in series.items()}
