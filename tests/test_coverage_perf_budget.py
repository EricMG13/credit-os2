"""Performance budget & admission tests for Coverage v2 (Spec §4.3 L166-L170)."""

import gc
import statistics
import sys
import threading
import time
import tracemalloc
from collections import OrderedDict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from typing import Any
from unittest.mock import patch

import coverage_perf_fixtures as pf
import pytest
from account_fixtures import account as value_account

from deploy_workflow import coverage_vocabulary as vocab
from deploy_workflow.accounts.watchlists import WatchlistStore
from react_frontend.coverage_engine import csv_export, http_routes, service_projections

_Q, _S, _C, _E = (f"/connected/coverage/{x}" for x in ("query", "series", "compare", "export"))
_METRICS = ("net_debt_to_ebitda", "gross_margin", "ebitda_margin", "interest_cover")


def _ms(fn: Any) -> tuple[float, Any]:
    t0 = time.perf_counter()
    res = fn()
    return (time.perf_counter() - t0) * 1000.0, res


def _latency(times: list[float]) -> dict[str, float]:
    times.sort()
    return {"p50": times[10], "p95": times[18], "max": times[-1]}


def _bench(fn: Any, check: Any) -> dict[str, float]:
    for _ in range(2):
        check(fn())
    return _latency([t for _ in range(20) for t, o in (_ms(fn),) if check(o) is None])


def _chk(r: tuple[Any, ...], rev: str, rows: int, total: int | None = None) -> None:
    assert r[0] == 200 and r[1]["schemaVersion"] == 2 and r[1]["snapshotRevision"] == rev
    d = r[1]["data"]
    ok = (len(d["series"]), len(d["periods"])) == (40, 12) if rows < 0 else len(d["rows"]) == rows
    assert ok and (rows < 0 or total in (None, d["totalCount"]))


def _m(rev: str, idx: int, scale: int) -> tuple[dict[str, Any], int, list[str]]:
    off, threshold = idx % 3, 250 + (idx * 7 % 23) * 4
    direction, sign = ("asc", 1) if idx % 2 else ("desc", -1)
    adjustment = lambda i, m: (i + m) % 7 * 35 + (i % 9 - 4) * 15
    keys = [i for i in range(scale) if 320 + adjustment(i, 0) > threshold]
    keys.sort(key=lambda i: (sign * adjustment(i, off), i))
    met, fam = _METRICS[off], "percent" if off else "multiple"
    ccy = ("USD", "EUR", "GBP")[idx // 3 % 3]
    filt = {"field": "cp1.ratio.net_debt_to_ebitda", "op": "gt"}
    filt["value"] = str(pf.D(threshold).scaleb(-2))
    req = {"snapshotRevision": rev, "cohortMetric": met, "periodKey": "FY:2024-Q4"}
    req |= {"cohortKey": ["FY", "2024-Q4", "consolidated", fam, ccy]}
    req |= {"sort": [{"field": f"cp1.ratio.{met}", "dir": direction}], "filter": filt}
    req["page"] = {"offset": off, "limit": 50}
    return req, len(keys), [f"iss-{i:04d}" for i in keys[off : off + 50]]


def _miss_bench(fx: pf.PerfFixture, rev: str, start: int) -> dict[str, float]:
    reqs = [_m(rev, i, fx.scale) for i in range(start, start + 22)]
    assert len({pf.json.dumps(r[0], sort_keys=True) for r in reqs}) == 22
    ring, lookups, send = fx.service.ring, [], partial(fx.clients[0].send, "POST", _Q)

    def observe(*args: Any, lookup: Any = ring.get_response) -> Any:
        result = lookup(*args)
        lookups.append(result is not None)
        return result

    with patch.object(ring, "get_response", side_effect=observe):
        times = []
        for req, count, exp_keys in reqs:
            ms, result = _ms(partial(send, req))
            _chk(result, rev, len(exp_keys), count)
            d, cs = result[1]["data"], result[1]["data"]["cohortStats"]
            assert d["totalCount"] > 0 and cs is not None and cs["count"] >= 3
            assert all(cs.get(k) is not None for k in ("median", "q1", "q3"))
            assert [row["key"] for row in d["rows"]] == exp_keys
            times.append(ms)
    assert lookups == [False] * 22
    return _latency(times[2:])


def _run_scale(fx: pf.PerfFixture) -> dict[str, Any]:
    cli, prin, n = fx.clients[0], fx.principals[0], fx.scale
    cold_ms, cold = _ms(lambda: cli.send("POST", _Q, {"page": {"offset": 0, "limit": 50}}))
    rev = cold[1]["snapshotRevision"]
    assert isinstance(rev, str) and rev
    _chk(cold, rev, 50, n)
    qh, ix = {"snapshotRevision": rev, "page": {"offset": 0, "limit": 50}}, iter(range(1, 30))
    sr = {"snapshotRevision": rev, "metrics": _METRICS, "transform": "indexed_100"}
    sr |= {"entities": [f"iss-{i:04d}" for i in range(10)], "anchorPeriod": "FY:2023-Q4"}
    sr["periods"] = pf.SERIES_PERIODS
    sq, send, cs = fx.service.query, cli.send, lambda r: _chk(r, rev, -1)
    p25 = lambda: sq(prin, {"snapshotRevision": rev, "page": {"offset": next(ix), "limit": 25}})
    ok50 = lambda r: _chk(r, rev, 50, n)
    out = {"rev": rev, "cold_ms": cold_ms, "http_miss": _miss_bench(fx, rev, 1)}
    out |= {"http_hit": _bench(lambda: send("POST", _Q, qh), ok50)}
    out |= {"svc_hit": _bench(lambda: sq(prin, qh), lambda e: ok50((200, e)))}
    out |= {"svc_miss": _bench(p25, lambda e: _chk((200, e), rev, 25, n))}
    out |= {"series_http": _bench(lambda: send("POST", _S, sr), cs)}
    return out | {"series_svc": _bench(lambda: fx.service.series(prin, sr), lambda e: cs((200, e)))}


def _run_rebuilt_and_conc(fx: pf.PerfFixture, rev_1: str) -> tuple[float, Any, Any]:
    cli, cli_b, admin = fx.clients
    assert admin.send("POST", "/connected/admin/market", {"action": "purge_history"})[0] == 200
    st_410, err, _ = cli.send("POST", _Q, {"snapshotRevision": rev_1})
    assert st_410 == 410 and err["error"] == "snapshot_expired"
    first_ms, first = _ms(lambda: cli.send("POST", _Q, {"page": {"offset": 0, "limit": 50}}))
    rev_2 = first[1]["snapshotRevision"]
    assert isinstance(rev_2, str) and rev_2 and rev_2 != rev_1
    _chk(first, rev_2, 50, fx.scale)
    rebuilt, mp = _miss_bench(fx, rev_2, 101), "/connected/coverage/meta"
    ra, rb = (c.send("GET", mp)[1]["snapshotRevision"] for c in (cli, cli_b))
    wa, wb = fx.priv_wls

    def _worker(i: int) -> float:
        c, rv, w = (cli_b, rb, wb) if i % 2 else (cli, ra, wa)
        exp = {f"iss-{2 * (i % 2) + j:04d}" for j in range(2)}
        req = {"snapshotRevision": rv, "scope": {"kind": "watchlist", "watchlistId": w}}
        ms, (st, b, _) = _ms(lambda: c.send("POST", _Q, req))
        dt = b["data"]
        assert st == 200 and dt["totalCount"] == 2 and {x["key"] for x in dt["rows"]} == exp
        return ms

    with ThreadPoolExecutor(max_workers=4) as pool:
        lat = _latency(list(pool.map(_worker, range(20))))
    for c, w in ((cli, wb), (cli_b, wa)):
        assert c.send("POST", _Q, {"scope": {"kind": "watchlist", "watchlistId": w}})[0] == 404
    return first_ms, rebuilt, lat


@contextmanager
def _suite_heap_frozen() -> Iterator[None]:
    """Keep objects the session already holds (the collected suite) out of collections the
    benchmark triggers; their full-GC pause stalls every in-flight request. The test's own
    garbage is still collected and timed."""
    gc.collect()
    gc.freeze()
    try:
        yield
    finally:
        gc.unfreeze()


def test_perf_budgets(tmp_path: pf.Path) -> None:
    with _suite_heap_frozen():
        o = pf.open_perf_fixture
        with o(tmp_path / "p150", 150) as fx150:
            r150 = _run_scale(fx150)
            reb_1, reb, conc = _run_rebuilt_and_conc(fx150, r150["rev"])
            c150, body = fx150.clients[0], b"{" + b" " * 66_000 + b"}"
            ms_big, (st_big, err_big, _) = _ms(lambda: c150.raw("POST", _Q, body))
            assert st_big == 413 and pf.json.loads(err_big)["error"] == "body_too_large"
            measured = {"body_65kb": ms_big}
            for key, req in pf.invalid_payloads().items():
                path = _S if key.startswith("series_") else _C if key == "compare_7" else _Q
                ms, (st, err, _) = _ms(partial(c150.send, "POST", path, req))
                assert st == 400 and err.get("error")
                measured[key] = ms
        with o(tmp_path / "p1000", 1000) as fx1000:
            r1000 = _run_scale(fx1000)
            exp = {"columns": ["qualitative.text"] * 450}
            ms_exp, (st_exp, _, _) = _ms(lambda: fx1000.clients[0].send("POST", _E, exp))
            assert st_exp == 413
        cells = [["A" * 20_000] for _ in range(500)]
        pytest.raises(csv_export.ExportTooLarge, csv_export.build_csv_bytes, ["Big"], cells)

        with o(tmp_path / "p4", 4, text_pad=1_200_000) as f4:
            status, page, _ = f4.clients[0].send("POST", _Q, {"page": {"limit": 4}})
            assert status == 200 and page["data"]["totalCount"] == 4
            assert len(page["data"]["rows"]) == 2
        with o(tmp_path / "p1", 1, text_pad=4_194_304) as f1:
            send = f1.clients[0].send
            ms_413, (st_413, e4, _) = _ms(lambda: send("POST", _Q, {"page": {"limit": 4}}))
            assert st_413 == 413 and e4["error"] == "response_too_large"
        print("Benchmarks in ms", r150, r1000, reb_1, reb, conc, measured, ms_exp, ms_413)
        queries = ("http_hit", "http_miss", "svc_hit", "svc_miss")
        for result, budget in ((r150, 50), (r1000, 200)):
            assert all(result[k]["p95"] < budget for k in queries)
            assert result["series_http"]["p95"] < 60 and result["series_svc"]["p95"] < 60
        assert reb["p95"] < 50.0 and conc["p95"] < 100.0
        assert all(ms < 50.0 for ms in (*measured.values(), ms_413))


def test_a_full_collection_over_the_suite_heap_leaves_the_concurrency_budget(tmp_path, monkeypatch):
    ballast = [
        pf._issuer_row(i) for i in range(4000)
    ]  # ~1M tracked objects, like a collected CI shard
    timers: list[threading.Timer] = []

    class _ForcedCollection(ThreadPoolExecutor):
        def __enter__(self):
            timers.append(t := threading.Timer(0.03, gc.collect))
            t.start()
            return super().__enter__()

    monkeypatch.setattr(sys.modules[__name__], "ThreadPoolExecutor", _ForcedCollection)
    try:
        with _suite_heap_frozen(), pf.open_perf_fixture(tmp_path / "p150", 150) as fx:
            rev = fx.clients[0].send("POST", _Q, {"page": {"offset": 0, "limit": 50}})[1][
                "snapshotRevision"
            ]
            _, _, conc = _run_rebuilt_and_conc(fx, rev)
    finally:
        for t in timers:
            t.join()
    del ballast
    assert conc["p95"] < 100.0


def test_json_limits_and_isolation(tmp_path: pf.Path) -> None:
    nt = pf.namedtuple("_Pair", "ok bad")(pf.D("1.25"), pf.D("NaN"))
    ls = type("_Seq", (list,), {})([pf.D("2.5")])
    js = service_projections.json_safe
    assert js({"nt": nt, "ls": ls}) == {"nt": ["1.25", None], "ls": ["2.5"]}
    enc, reply = http_routes._encode_bounded, http_routes._json_reply
    lim, J = http_routes.MAX_JSON_RESPONSE_BYTES, pf.json.loads
    for doc in ({"name": "\u0000name"}, {"x": "\u0000name", "name": 1}):
        assert J(enc(doc) or b"") == doc
    D, env = pf.D, {"schemaVersion": 2, "snapshotRevision": "r", "warnings": [], "generatedAt": "d"}
    pad = lim - len(pf.json.dumps(env | {"data": {"s": ""}}, ensure_ascii=False))
    assert len(reply(env | {"data": {"s": "a" * pad}}).body) == lim
    rep_over = reply(env | {"data": {"s": "a" * (pad + 1)}})
    assert rep_over.status == 413 and rep_over.body["error"] == "response_too_large"
    fit_dec = "1." + "0" * (lim - 11)
    assert enc({"d": D(fit_dec)}, safe=True) == b'{"d": "' + fit_dec.encode() + b'"}'
    assert enc({"d": D("-0.0000000")}, limit=15, safe=True) == b'{"d": "-0E-7"}'
    big = ("1" + "0" * 5_000_000, "1." + "0" * 5_000_000, "1e5000000")
    frac = ("1." + "0" * 4_194_295, "1." + "0" * 4_194_294, "-0." + "0" * 5 + "1" * 4_194_290)
    sub = type("DecimalSubclass", (D,), {"__slots__": ("slot",)})
    cs = [(env | {"data": {"s": "x" * 10_000_000}}, lim, False)]
    cs += [({"d": cls("1." + "0" * 2_097_143)}, lim // 2, True) for cls in (D, sub)]
    for pl, lm, sf in cs + [({"d": D(s)}, lim, True) for s in (*big, *frac)]:
        tracemalloc.start()
        try:
            cur, _ = tracemalloc.get_traced_memory()
            out, (_, peak) = enc(pl, limit=lm, safe=sf), tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert out is None and (peak - cur) < 256_000
    for bad_val in (float("nan"), float("inf")):
        pytest.raises(ValueError, reply, env | {"data": {"x": bad_val}})
    with patch.object(http_routes, "check_deadline", wraps=http_routes.check_deadline) as check:
        for seq in ([1] * 10_000, ["a"] * 10_000):
            check.reset_mock()
            assert enc(seq) is not None and check.call_count >= 30
    with pf.open_perf_fixture(tmp_path, 60) as fx:
        p, cli, req = fx.principals[0], fx.clients[0], {"page": {"offset": 0, "limit": 50}}
        r1 = fx.service.query(p, req)
        r1["data"]["rows"].clear()
        r1["data"]["totalCount"] = 0
        r2 = fx.service.query(p, req)
        assert r1["data"] is not r2["data"]
        _chk((200, r2), r2["snapshotRevision"], 50, 60)
        r2["data"]["rows"].clear()
        _chk(cli.send("POST", _Q, req), r2["snapshotRevision"], 50, 60)
    row = {"key": "i", "name": "N", "rv": {"mid": "300"}, "qualitativeText": "A" * 2500}
    env_50 = env | {"data": {"rows": [row | {"key": f"i-{i}"} for i in range(50)]}}
    runs = [_ms(lambda: reply(env_50)) for _ in range(10)]
    assert all(p.status == 200 and len(J(p.body)["data"]["rows"]) == 50 for _, p in runs)
    assert statistics.median(t for t, _ in runs) < 5.0


def test_row_json_purge_eviction_and_cross_scope_leg_keys() -> None:
    h, t = [1], lambda k, v: {"key": k, "rv": {"Mid": pf.D(v)}}
    mk = lambda k, s, ts: {"key": k, "runSector": s, "tranches": ts}
    ta = [t("tr-1", 101), t("dup", 102), t("dup", 103)]
    u = [mk("A", "Energy", ta), mk("B", "Media", [t("tr-1", 201)])]
    ss, S, e_fn = pf.snapshot_store, pf.service.CoverageService, http_routes._encode_safe
    ring, au = ss.SnapshotRing(history_revision_fn=lambda: h[0]), pf.authz.CoverageAuthorizer(None)
    kf = lambda _p: ss.SnapshotKey("l", None, 1, h[0], "s", (), "g", "d", "w")
    svc = S(ring=ring, authorizer=au, key_builder=kf, universe_builder=lambda _p: {"universe": u})
    ext = lambda d: [(r["issuerKey"], r["key"], r["rv"]["Mid"]) for r in d["data"]["rows"]]
    p = pf.authz.Principal(None, "local_user")
    raw = partial(svc.query_json, p, encode_fn=e_fn)
    g = lambda sc=None: ext(pf.json.loads(raw({"mode": "instruments", "scope": sc}) or b""))
    er = [("A", "dup", "102"), ("A", "dup", "103"), ("A", "tr-1", "101")]
    assert g({"kind": "sector", "value": "Energy"}) == er and g() == [*er, ("B", "tr-1", "201")]
    assert g({"kind": "sector", "value": "Media"}) == [("B", "tr-1", "201")]
    assert svc._row_bytes
    svc._row_json[("stale", "ts")] = {"k": b"v"}
    h[0], purge = 2, svc.on_market_history_purged
    purge(h[0])
    assert svc._row_json == {} and svc._row_bytes == {} and svc._traces == {}
    pe = lambda v, m: (h.__setitem__(0, h[0] + 1), purge(h[0]), e_fn(v, m))[2]
    pytest.raises(ss.SnapshotExpired, svc.query_json, p, {"mode": "instruments"}, pe)
    assert svc._row_json == {} and svc._row_bytes == {} and svc._traces == {}


def test_full_row_json_cache_still_caches_a_new_scope() -> None:
    svc = pf.service.CoverageService(
        ring=pf.snapshot_store.SnapshotRing(),
        authorizer=pf.authz.CoverageAuthorizer(None),
        key_builder=lambda _: pf.snapshot_store.SnapshotKey(
            "lib", None, 0, 0, "standing", (), "signal", "hour", "none"
        ),
        universe_builder=lambda _: {
            "universe": [{"key": f"issuer-{i:02d}", "runSector": "Energy"} for i in range(32)]
        },
    )
    principal = pf.authz.Principal(None, "local_user")
    # Each encoder has its own row-byte keys. Distinct page limits bypass the response cache.
    for limit in range(32, 160):
        assert svc.query_json(
            principal, {"page": {"limit": limit}}, partial(http_routes._encode_safe)
        )
    # A new encoder must still encode the same 32 rows on each page once the cache is full.
    with patch.object(http_routes, "_encode_safe", wraps=http_routes._encode_safe) as encoder:
        for limit in (160, 161):
            assert svc.query_json(principal, {"page": {"limit": limit}}, encoder)
        assert encoder.call_count == 2 * (1 + 32)

    scope = {"kind": "sector", "value": "Energy"}
    with patch.object(type(svc), "_project_scope", wraps=svc._project_scope) as project_scope:
        for limit in (1, 2):
            reply = svc.query_json(
                principal, {"scope": scope, "page": {"limit": limit}}, http_routes._encode_safe
            )
            assert reply is not None and len(pf.json.loads(reply)["data"]["rows"]) == limit
    project_scope.assert_called_once()


def _mon_slice(d: dict[str, Any]) -> bytes:
    keys = ("portfolioSummary", "signalState", "signalStories", "monitor")
    return pf.json.dumps({k: d[k] for k in keys}, sort_keys=True, separators=(",", ":")).encode()


def _mon_spy() -> Any:
    sp = service_projections
    return patch.object(sp, "monitor_context", wraps=sp.monitor_context)


def _sk(rev: int = 1, runs: Any = (), wl: str = "w") -> Any:
    return pf.snapshot_store.SnapshotKey("lib", None, 1, rev, "s", runs, "g", "h", wl)


def _mk_svc(u: list[dict[str, Any]], stories: Any = None, wl: Any = None, **kw: Any) -> Any:
    r = kw.get("ring") or pf.snapshot_store.SnapshotRing(history_revision_fn=lambda: 1)
    au, kb = kw.get("au") or pf.authz.CoverageAuthorizer(wl), kw.get("kb") or (lambda _p: _sk())
    ub = lambda _p: {"universe": u, "rvLoaded": True, "signalStories": stories or {}}
    d: dict[str, Any] = {"ring": r, "authorizer": au, "key_builder": kb, "watchlist_store": wl}
    d |= {"universe_builder": ub, "clock": lambda: datetime(2026, 12, 5, 12, tzinfo=UTC)}
    return pf.service.CoverageService(**d)


def _row(k: str, dm: Any, **kw: Any) -> dict[str, Any]:
    rv = dm if isinstance(dm, dict) else {"mid_3y_dm": dm}
    return {"key": k, "runState": "Delivered", "currency": "USD", "rv": rv} | kw


def _assert_parity_case() -> None:
    cx = ("FY", "2024-Q4", "consolidated", "multiple", "USD")
    cp = ("FY", "2024-Q4", "consolidated", "percent", "USD")
    rx = lambda v, **kw: {"value": v, "unit": "x", "cohort_key": cx} | kw
    rp = lambda v, u="%": {"value": v, "unit": u, "cohort_key": cp}
    em, cy = "ebitda_margin", "FY:2024-Q4"
    k0 = ("total_debt_to_ebitda", "ebitda_to_cash_interest")
    k1 = ("gross_leverage", "interest_cover")
    per = lambda n, e, k, v: {n[0]: rx(n[1]), em: rp(*e), k[0]: rx(v[0]), k[1]: rx(v[1])}
    d0 = per(("net_debt_to_ebitda", "3.50"), ("0.20", "fraction"), k0, ("4.00", "2.00"))
    d1 = per(("net_debt_to_ebitda", "4.00"), ("25%",), k0, ("5.00", "2.50"))
    d2 = per(("net_leverage", "5.00"), ("30.00",), k1, ("6.00", "3.50"))
    c0 = {"ratio": {em: rp("0.20", "fraction")}, "ratios": {cy: d0}}
    c1 = {"ratio": {"net_lev": rx("4.00"), em: rp("25%")}}
    c2 = {"ratio": {"net_leverage": rx("5.00"), em: rp("30.00")}}
    r0 = _row("i0", {"mid_3y_dm": "300", "Δ1M": "0.50", "mid_ytm": "7.00"}, runFolder="run-0")
    r0 |= {"runAsOf": "2024-12-31", "cp1": c0, "cp1.ratio.net_lev": rx("3.10", source="dot")}
    r1 = _row("i1", {"mid_3y_dm": "999", "Δ1M": "0.25", "mid_ytm": "8.00%"}, cp1=c1)
    r1 |= {"ratios": {cy: d1}, "rv.mid_3y_dm": {"value": "400", "source": "dot-rv"}}
    r2 = _row("i2", {"mid_3y_dm": "500", "Δ1M": "1.00", "mid_ytm": "9.00"}, cp1=c2)
    r2 |= {"ratios": {cy: d2}}
    rows = [r0, r1, r2]
    for i, r in enumerate(rows):
        r |= {"name": f"I{i}", "runSector": "Energy", "ratingRank": 14 + i}
        r["factors"] = {"Scale": (4, 2, 3)[i]}
    pl = {"universe": rows, "rvLoaded": True}
    entry = pf.snapshot_store.SnapshotEntry("r1", _sk(0), 0.0, "2026-12-01T00:00:00Z", 0, pl)
    traces: dict[str, Any] = {}
    reg = lambda rec: traces.setdefault(f"t{len(traces)}", rec) and f"t{len(traces) - 1}"
    mc, D = service_projections.monitor_context, pf.D
    lm = mc(entry, {"kind": "all"}, (rows, rows), {"periodKey": None}, reg)["monitor"]
    sl = lm["sectors"][0]["medians"]
    assert (lm["medianDm"], lm["medianChange"]) == (D("400"), D("0.50"))
    assert (sl["net_lev"]["value"], sl[em]["value"]) == (D("4"), D("25"))
    assert traces[lm["medianDmTraceId"]]["operands"][1]["source"] == "dot-rv"
    assert traces[sl["net_lev"]["traceId"]]["operands"][0]["source"] == "dot"
    dm = mc(entry, {"kind": "all"}, (rows, rows), {"periodKey": cy}, reg)["monitor"]
    sd, bd = dm["sectors"][0]["medians"], dm["ratingBuckets"][0]["medians"]
    assert (sd["net_lev"]["value"], sd[em]["value"]) == (D("4"), D("25"))
    gs = [bd[k]["value"] for k in ("grossLev", "interestCover", "ytm")]
    assert gs == [D("5"), D("2.5"), D("8")]
    assert traces[sd["net_lev"]["traceId"]]["operands"][0]["value"] == D("3.50")


def test_monitor_context_row_record_budget_and_equivalence(tmp_path: pf.Path) -> None:
    e_fn = http_routes._encode_safe
    with pf.open_perf_fixture(tmp_path / "rr150", 150) as fx:
        prin = fx.principals[0]
        cold = fx.service.query_json(prin, {"page": {"offset": 0, "limit": 50}}, e_fn)
        rev = pf.json.loads(cold or "{}")["snapshotRevision"]
        with patch.object(vocab, "row_record", wraps=vocab.row_record) as rr:
            out = fx.service.query_json(prin, _m(rev, 1, 150)[0], e_fn)
            assert out is not None and rr.call_count <= 300
        with patch.object(vocab, "row_record", wraps=vocab.row_record) as rr:
            p_res = fx.service.query(prin, {"snapshotRevision": rev, "periodKey": "FY:2024-Q4"})
            assert rr.call_count == 0
        mon = p_res["data"]["monitor"]
        assert (mon["excludedCount"], mon["medianRank"], mon["medianChange"]) == (0, 12, "0.75")
        assert len(mon["sectors"]) == 8 and len(mon["ratingBuckets"]) == 5
    _assert_parity_case()


def test_monitor_cache_issuers_pagination_sort_reuse_and_isolation(tmp_path: pf.Path) -> None:
    with pf.open_perf_fixture(tmp_path / "pg60", 60) as fx:
        prin, svc = fx.principals[0], fx.service
        rev = svc.meta(prin)["snapshotRevision"]
        base, s = {"snapshotRevision": rev}, lambda d: [{"field": "issuer.name", "dir": d}]
        ck_l = ["FY", "2024-Q4", "consolidated", "multiple", "USD"]
        ex = base | {"mode": "issuers", "search": "", "includeUnverified": False}
        s_ex = [{"field": "cp1.ratio.net_debt_to_ebitda", "dir": "desc"}]
        ex |= {"cohortMetric": "net_debt_to_ebitda", "clientNonce": "n1", "cohortKey": ck_l}
        ex |= {"sort": s_ex, "page": {"offset": 4, "limit": 10}}
        q = lambda d, o: svc.query(prin, base | {"sort": s(d), "page": {"offset": o, "limit": 10}})
        with _mon_spy() as spy:
            pg, rs, xr = [q("asc", i) for i in (0, 1, 2)], q("desc", 0), svc.query(prin, ex)
            js = base | {"sort": s("desc"), "page": {"offset": 3, "limit": 10}}
            rj = svc.query_json(prin, js, http_routes._encode_safe)
        assert spy.call_count == 1 and rj is not None
        assert len({_mon_slice(r["data"]) for r in (*pg, rs, xr, pf.json.loads(rj))}) == 1
        orders = [[r["key"] for r in r["data"]["rows"]] for r in (pg[0], pg[1], rs)]
        assert orders[0] != orders[1] and orders[0] != orders[2]
        m0 = pg[0]["data"]["monitor"]
        tk = ("medianDmTraceId", "medianChangeTraceId", "medianRankTraceId")
        tids = [m0[k] for k in tk if k in m0]
        grp = (*m0["sectors"], *m0["ratingBuckets"])
        tids.extend(c["traceId"] for g in grp for c in g["medians"].values() if "traceId" in c)
        trs = [svc.trace(prin, t, requested_revision=rev) for t in tids]
        assert len(tids) >= 2 and all(tr and tr["data"]["operands"] for tr in trs)
        expected = _mon_slice(pg[0]["data"])
        m0["sectors"].clear()
        m0["medianRank"] = -1
        pg[0]["data"]["signalStories"]["poison"] = {"count7d": 99}
        raw = svc._query_impl(prin, base | {"page": {"offset": 5, "limit": 10}})[3]
        assert isinstance(raw, dict)
        raw["monitor"]["sectors"].clear()
        raw["monitor"]["medianRank"] = -99
        assert _mon_slice(q("asc", 6)["data"]) == expected


def _mk_wl_env(p: pf.Path, specs: list[tuple[int, str, list[str]]]) -> tuple[Any, ...]:
    p.mkdir(mode=0o700)
    wl_s, now = WatchlistStore(p), datetime(2026, 12, 5, 12, tzinfo=UTC)
    em = lambda i: f"u{i}@t.org"
    mk_a = lambda i: value_account(
        i, f"U{i}", em(i), "analyst", tenant_id="t", object_id=f"o{i}", created_at=now
    )
    accts = {i: mk_a(i) for i in {s[0] for s in specs}}
    item = lambda nm, its: {"name": nm, "kind": "issuers", "shared": False, "items": its}
    wls = {nm: wl_s.create(accts[i], item(nm, its), now=now) for i, nm, its in specs}
    return wl_s, [accts[i] for i in sorted(accts)], wls, now


def _make_isolation_service(tmp_path: pf.Path) -> tuple[Any, WatchlistStore, dict[str, int], Any]:
    ib = ["iss-3", "iss-4", "iss-5"]
    specs = [(1, "A1", ["iss-0", "iss-1", "iss-2"]), (1, "A2", ib), (2, "B1", ib)]
    wl_s, (acct_a, acct_b), wls, now = _mk_wl_env(tmp_path / "accounts", specs)
    hr, ro, ss = {"v": 1}, {"run-a": 1}, pf.snapshot_store
    au = pf.authz.CoverageAuthorizer(wl_s, run_owner_lookup=ro.get)
    rc = {"standing:CLO": "OW", "standing:HY": "UW", "run:run-a:CLO": "Strong OW"}
    recs = {k: {"finalRecommendation": v} for k, v in rc.items()}
    tc = (("lo", 100, "0.1"), ("hi", 500, "0.9"))
    rvt = lambda d, c: {"mid_3y_dm": pf.D(d), "Δ1M": pf.D(c)}
    u = [_row(f"iss-{i}", pf.D(200 + i), name=f"I{i}", runSector="Energy") for i in range(6)]
    for i, x in enumerate(u):
        tr = [{"key": f"iss-{i}:{s}", "rv": rvt(d, c)} for s, d, c in tc]
        x |= {"ratingRank": 14 + (i % 3), "recommendations": recs, "tranches": tr}
        x["rv"]["Δ1M"] = pf.D("0.5")
    stories = {f"iss-{i}": {"count7d": i + 1} for i in range(6)}
    kb = lambda p: _sk(hr["v"], (("run-a", "r1"),), f"wl-{p.account.id if p.account else 0}")
    rg = ss.SnapshotRing(history_revision_fn=lambda: hr["v"])
    svc = _mk_svc(u, stories, wl_s, ring=rg, au=au, kb=kb)
    pa, pb = pf.authz.Principal(acct_a, "account"), pf.authz.Principal(acct_b, "account")
    return svc, wl_s, hr, (pa, pb, wls, now, ro)


def _assert_ref_and_wl(svc: Any, wl_s: WatchlistStore, meta: Any, revs: tuple[str, str]) -> None:
    pa, pb, wls, now, ro = meta
    rev_a, rev_b = revs
    c_ref, h_ref = {"kind": "standing", "key": "CLO"}, {"kind": "standing", "key": "HY"}
    r_ref = {"kind": "run", "key": "CLO", "runFolder": "run-a"}
    refs = ((c_ref, "OW"), (h_ref, "UW"), (None, "Blank"), (r_ref, "Strong OW"))
    se, ad = pf.snapshot_store.SnapshotExpired, pf.authz.AuthzDenied
    with _mon_spy() as spy:
        q = lambda p, rv, **kw: svc.query(p, {"snapshotRevision": rv} | kw)
        res = [q(pa, rev_a, recommendationReference=rf) if rf else q(pa, rev_a) for rf, _ in refs]
        got_r = [r["data"]["monitor"]["recommendations"] for r in res]
        assert spy.call_count == 4 and got_r == [{lb: 6} for _, lb in refs]
        run_tid = res[-1]["data"]["monitor"]["medianRankTraceId"]
        assert svc.trace(pa, run_tid, requested_revision=rev_a) is not None
        pytest.raises(se, svc.trace, pb, run_tid, requested_revision=rev_a)
        pg_r = q(pa, rev_a, recommendationReference=r_ref, page={"offset": 1, "limit": 2})
        assert pg_r["data"]["monitor"]["medianRankTraceId"] == run_tid and spy.call_count == 4
        ro["run-a"] = 2
        pytest.raises(ad, svc.trace, pa, run_tid, requested_revision=rev_a)
        ro["run-a"] = 1
        sc = {k: {"kind": "watchlist", "watchlistId": wls[k]["id"]} for k in ("A1", "A2", "B1")}
        st = lambda p, rv, k: set(q(p, rv, scope=sc[k])["data"]["signalStories"])
        assert st(pa, rev_a, "A1") == {"iss-0", "iss-1", "iss-2"}
        assert st(pa, rev_a, "A2") == st(pb, rev_b, "B1") == {"iss-3", "iss-4", "iss-5"}
        pytest.raises(ad, svc.query, pb, {"snapshotRevision": rev_b, "scope": sc["A1"]})
        it4 = ["iss-0", "iss-1", "iss-2", "iss-3"]
        upd = {"name": "A1", "kind": "issuers", "shared": False, "items": it4}
        wl_s.update(pa.account, wls["A1"]["id"], upd, expected_revision=1, now=now)
        assert st(pa, rev_a, "A1") == {"iss-0", "iss-1", "iss-2", "iss-3"} and spy.call_count == 8


def test_monitor_cache_isolation_instruments_sort_cap_and_purge(tmp_path: pf.Path) -> None:
    svc, wl_s, hr, meta = _make_isolation_service(tmp_path)
    pa, pb = meta[0], meta[1]
    rev_a, rev_b = svc.meta(pa)["snapshotRevision"], svc.meta(pb)["snapshotRevision"]
    _assert_ref_and_wl(svc, wl_s, meta, (rev_a, rev_b))
    pg2, fb = lambda o: {"offset": o, "limit": 2}, {"snapshotRevision": rev_a}
    ib, sd = fb | {"mode": "instruments"}, lambda d: [{"field": "rv.mid_3y_dm", "dir": d}]
    with _mon_spy() as spy:
        im = lambda d, o: svc.query(pa, ib | {"sort": sd(d), "page": pg2(o)})["data"]["monitor"]
        got_dm = [im(d, o)["medianDm"] for d, o in (("asc", 0), ("asc", 1), ("desc", 0))]
        assert got_dm == ["100", "100", "500"] and spy.call_count == 2
    flt = lambda v: {"op": "gt", "field": "rv.mid_3y_dm", "value": v}
    q_flt = lambda v, o=0: svc.query(pa, fb | {"filter": flt(v), "page": pg2(o)})
    for i in (*range(128), -1, *range(128, 138)):
        q_flt(0, 1) if i < 0 else q_flt(i)
    assert len(svc._monitor_cache[next(g for g in svc._monitor_cache if g[0] == rev_a)]) == 128
    with _mon_spy() as spy:
        q_flt(0, 2)
        assert spy.call_count == 0
        q_flt(1, 1)
        assert spy.call_count == 1
    svc._monitor_cache[("stale", "ts")] = OrderedDict([(("k",), {"x": 1})])
    hr["v"] = 2
    svc.on_market_history_purged(2)
    assert not any((svc._monitor_cache, svc._row_json, svc._row_bytes, svc._traces))

    def pdb(*a: Any, orig: Any = service_projections.monitor_context) -> Any:
        res = orig(*a)
        hr["v"] += 1
        svc.on_market_history_purged(hr["v"])
        return res

    with patch.object(service_projections, "monitor_context", side_effect=pdb):
        pytest.raises(pf.snapshot_store.SnapshotExpired, svc.query, pa, {})
    assert not (svc._monitor_cache or svc._traces)


def test_monitor_issuers_sort_dups_and_concurrency(tmp_path: pf.Path) -> None:
    ks, recs = ("c", "a", "b"), ("OW", "UW", "Neutral")
    u = [_row(f"iss-{k}", pf.D(300 - i * 50), name=f"I{k}") for i, k in enumerate(ks)]
    for i, x in enumerate(u):
        x |= {"runSector": "Energy", "ratingRank": 14 + i, "finalRecommendation": recs[i]}
        x["factors"], x["rv"]["Δ1M"] = {"Scale": 2 + i}, pf.D(f"0.{i + 1}")
    stories = {f"iss-{k}": {"count7d": i + 1} for i, k in enumerate(ks)}
    prin = pf.authz.Principal(None, "local_user")
    asc = {"sort": [{"field": "rv.mid_3y_dm", "dir": "asc"}]}
    desc = {"sort": [{"field": "rv.mid_3y_dm", "dir": "desc"}]}
    s1, s2 = _mk_svc(u, stories), _mk_svc(u, stories)
    rs = (s1.query(prin, asc), s2.query(prin, desc), s1.query(prin, desc), s2.query(prin, asc))
    assert len({_mon_slice(r["data"]) for r in rs}) == 1
    dm1, dm2 = (r["data"]["monitor"]["medianDmTraceId"] for r in rs[:2])
    assert dm1 == dm2 and list(rs[0]["data"]["signalStories"]) == ["iss-a", "iss-b", "iss-c"]
    tr1 = s1.trace(prin, dm1, requested_revision=rs[0]["snapshotRevision"])
    tr2 = s2.trace(prin, dm2, requested_revision=rs[1]["snapshotRevision"])
    assert tr1 and tr2 and tr1["data"]["operands"] == tr2["data"]["operands"]
    assert [o["issuerKey"] for o in tr1["data"]["operands"]] == ["iss-a", "iss-b", "iss-c"]

    wl_s, (acct,), wls, _ = _mk_wl_env(tmp_path / "wl", [(1, "W", ["d1", "d2", "x0", "x1"])])
    d2 = [_row(f"d{i}", pf.D(v), issuerKey="dup2") for i, v in ((1, 100), (2, 500))]
    rd = [_row(k, pf.D(v)) for k, v in (("dup", 100), ("dup", 500), ("x0", 200), ("x1", 300))] + d2
    sd, pa = _mk_svc(rd, wl=wl_s), pf.authz.Principal(acct, "account")
    w = {"scope": {"kind": "watchlist", "watchlistId": wls["W"]["id"]}}
    dm = lambda q: sd.query(pa, q)["data"]["monitor"]["medianDm"]
    with _mon_spy() as spy:
        assert (dm(asc), dm(desc), dm(asc | w), dm(desc | w)) == ("150", "400", "200", "300")
        assert spy.call_count == 4

    hr, hr_lock, ss = [1], threading.Lock(), pf.snapshot_store
    rg = ss.SnapshotRing(history_revision_fn=lambda: hr[0])
    sc = _mk_svc(u, ring=rg, kb=lambda _p: _sk(hr[0]))

    def worker(idx: int) -> None:
        if idx % 6 == 5:
            with hr_lock:
                hr[0] += 1
                sc.on_market_history_purged(hr[0])
            return
        try:
            srt = [{"field": "rv.mid_3y_dm", "dir": "asc" if idx % 2 else "desc"}]
            rep = sc.query(prin, {"sort": srt, "page": {"offset": idx % 2, "limit": 2}})
            tid = rep["data"]["monitor"]["medianDmTraceId"]
            tr = sc.trace(prin, tid, requested_revision=rep["snapshotRevision"])
            assert tr is None or len(tr["data"]["operands"]) == 3
        except ss.SnapshotExpired:
            pass

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(worker, range(18)))
    hr[0] += 1
    sc.on_market_history_purged(hr[0])
    assert not (sc._monitor_cache or sc._traces)
