"""Performance budget & admission tests for Coverage v2 (Spec §4.3 L166-L170)."""

import statistics
import time
import tracemalloc
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any
from unittest.mock import patch

import coverage_perf_fixtures as pf
import pytest

from react_frontend.coverage_engine import csv_export, http_routes, service_projections

_Q, _S, _C, _E = (f"/connected/coverage/{x}" for x in ("query", "series", "compare", "export"))
_METRICS = ("net_debt_to_ebitda", "gross_margin", "ebitda_margin", "interest_cover")
_ENV = {"schemaVersion": 2, "snapshotRevision": "r", "warnings": [], "generatedAt": "d"}


def _ms(fn: Any) -> tuple[float, Any]:
    t0 = time.perf_counter()
    return (res := fn(), (time.perf_counter() - t0) * 1000.0)[1], res


def _latency(times: list[float]) -> dict[str, float]:
    s = sorted(times)
    return {"p50": s[10], "p95": s[18], "max": s[-1]}


def _bench(fn: Any, check: Any) -> dict[str, float]:
    [check(fn()) for _ in range(2)]
    return _latency([t for _ in range(20) for t, o in (_ms(fn),) if check(o) is None])


def _chk(r: tuple[Any, ...], rev: str, rows: int, total: int | None = None) -> None:
    d = r[1]["data"]
    ok = (len(d["series"]), len(d["periods"])) == (40, 12) if rows < 0 else len(d["rows"]) == rows
    assert r[0] == 200 and r[1]["schemaVersion"] == 2 and r[1]["snapshotRevision"] == rev and ok
    assert rows < 0 or total in (None, d["totalCount"])


def _m(rev: str, idx: int, scale: int) -> tuple[dict[str, Any], int, list[str]]:
    off, threshold = idx % 3, 250 + (idx * 7 % 23) * 4
    direction, sign = ("asc", 1) if idx % 2 else ("desc", -1)
    adj = lambda i, m: (i + m) % 7 * 35 + (i % 9 - 4) * 15
    keys = [i for i in range(scale) if 320 + adj(i, 0) > threshold]
    keys.sort(key=lambda i: (sign * adj(i, off), i))
    met, fam = _METRICS[off], "percent" if off else "multiple"
    ccy, val = ("USD", "EUR", "GBP")[idx // 3 % 3], str(pf.D(threshold).scaleb(-2))
    filt = {"field": "cp1.ratio.net_debt_to_ebitda", "op": "gt", "value": val}
    req: dict[str, Any] = {"snapshotRevision": rev, "cohortMetric": met, "periodKey": "FY:2024-Q4"}
    req |= {"cohortKey": ["FY", "2024-Q4", "consolidated", fam, ccy], "filter": filt}
    req |= {"sort": [{"field": f"cp1.ratio.{met}", "dir": direction}]}
    req["page"] = {"offset": off, "limit": 50}
    return req, len(keys), [f"iss-{i:04d}" for i in keys[off : off + 50]]


def _miss_bench(fx: pf.PerfFixture, rev: str, start: int) -> dict[str, float]:
    reqs = [_m(rev, i, fx.scale) for i in range(start, start + 22)]
    assert len({pf.json.dumps(r[0], sort_keys=True) for r in reqs}) == 22
    ring, lookups, times, send = fx.service.ring, [], [], partial(fx.clients[0].send, "POST", _Q)
    obs = lambda *a, f=ring.get_response: (r := f(*a), lookups.append(r is not None))[0]
    with patch.object(ring, "get_response", side_effect=obs):
        for req, cnt, exp_k in reqs:
            times.append((s := _ms(partial(send, req)))[0])
            _chk(s[1], rev, len(exp_k), cnt)
            d, cs = s[1][1]["data"], s[1][1]["data"]["cohortStats"]
            assert d["totalCount"] > 0 and cs and cs["count"] >= 3
            assert all(cs.get(k) is not None for k in ("median", "q1", "q3"))
            assert [row["key"] for row in d["rows"]] == exp_k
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
        req = {"snapshotRevision": rv, "scope": {"kind": "watchlist", "watchlistId": w}}
        ms, (st, b, _) = _ms(lambda: c.send("POST", _Q, req))
        exp = {f"iss-{2 * (i % 2) + j:04d}" for j in range(2)}
        assert st == 200 and b["data"]["totalCount"] == 2
        assert {r["key"] for r in b["data"]["rows"]} == exp
        return ms

    with ThreadPoolExecutor(max_workers=4) as pool:
        lat = _latency(list(pool.map(_worker, range(20))))
    for c, w in ((cli, wb), (cli_b, wa)):
        assert c.send("POST", _Q, {"scope": {"kind": "watchlist", "watchlistId": w}})[0] == 404
    return first_ms, rebuilt, lat


def _bounded_none(fn: Any) -> None:
    tracemalloc.start()
    try:
        cur, _ = tracemalloc.get_traced_memory()
        out, (_, peak) = fn(), tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert out is None and (peak - cur) < 256_000


def test_perf_budgets(tmp_path: pf.Path) -> None:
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
        r1000, exp = _run_scale(fx1000), {"columns": ["qualitative.text"] * 450}
        ms_exp, (st_exp, _, _) = _ms(lambda: fx1000.clients[0].send("POST", _E, exp))
        assert st_exp == 413
    cells = [["A" * 20_000] for _ in range(500)]
    pytest.raises(csv_export.ExportTooLarge, csv_export.build_csv_bytes, ["Big"], cells)
    with o(tmp_path / "p4", 4, text_pad=1_200_000) as f4:
        ms_413, (st_413, e4, _) = _ms(
            partial(f4.clients[0].send, "POST", _Q, {"page": {"limit": 4}})
        )
        assert st_413 == 413 and e4["error"] == "response_too_large"
    print("Benchmarks in ms", r150, r1000, reb_1, reb, conc, measured, ms_exp, ms_413)
    queries = ("http_hit", "http_miss", "svc_hit", "svc_miss")
    for result, budget in ((r150, 50), (r1000, 200)):
        assert all(result[k]["p95"] < budget for k in queries)
        assert result["series_http"]["p95"] < 60 and result["series_svc"]["p95"] < 60
    assert reb["p95"] < 50.0 and conc["p95"] < 100.0
    assert all(ms < 50.0 for ms in (*measured.values(), ms_413))


def test_json_limits() -> None:
    sp = service_projections
    a = pf.namedtuple("_P", "ok bad")(pf.D("1.25"), pf.D("NaN"))
    b = type("_S", (list,), {})([pf.D("2.5")])
    assert sp.json_safe({"nt": a, "ls": b}) == {"nt": ["1.25", None], "ls": ["2.5"]}
    enc, reply, fok = http_routes._encode_bounded, http_routes._json_reply, http_routes._fast_ok
    lim, J, D = http_routes.MAX_JSON_RESPONSE_BYTES, pf.json.loads, pf.D
    for doc in ({"name": "\u0000name"}, {"x": "\u0000name", "name": 1}):
        assert J(enc(doc) or b"") == doc
    pad = lim - len(pf.json.dumps(_ENV | {"data": {"s": ""}}, ensure_ascii=False))
    rep_over = reply(_ENV | {"data": {"s": "a" * (pad + 1)}})
    assert len(reply(_ENV | {"data": {"s": "a" * pad}}).body) == lim and rep_over.status == 413
    assert rep_over.body["error"] == "response_too_large"
    fit_dec = "1." + "0" * (lim - 11)
    assert enc({"d": D(fit_dec)}, safe=True) == b'{"d": "' + fit_dec.encode() + b'"}'
    assert enc({"d": D("-0.0000000")}, limit=15, safe=True) == b'{"d": "-0E-7"}'
    pr = sp.recommended(pf._issuer_row(0), {"kind": "none"}, False)
    e_py = http_routes._Enc(lim, safe=True)
    e_py.write(pr)
    assert fok(pr) and enc(pr, safe=True) == bytes(e_py.buf)
    big_i, cyc = {"x": 1 << 200}, {}
    cyc["self"] = cyc
    assert not fok(big_i) and J(enc(big_i) or b"") == big_i
    pytest.raises(ValueError, enc, cyc)
    assert fok(dn := {"d": D("NaN")}) and enc(dn, safe=True) == b'{"d": null}'
    assert fok(d1 := {"d": D("1e101")}) and enc(d1, safe=True) == b'{"d": "1E+101"}'
    SS, SF = type("SS", (str,), {"__str__": lambda _: "bad"}), type("SF", (float,), {})
    assert enc(SF("nan"), safe=True) == b"null" and enc({"x": SS("ok")}) == b'{"x": "ok"}'
    sd = {"d": (sub := type("DecimalSubclass", (D,), {"__slots__": ("slot",)}))("1.5")}
    assert not fok(sd) and enc(sd, safe=True) == b'{"d": "1.5"}'
    dag = pf.reduce(lambda x, _: {"l": x, "r": x}, range(10), {"x": "a" * 10_000})
    px = "x" * 10_000_000
    ov = (_ENV | {"data": {"s": px}}, OrderedDict({"s": px}), SS(px))
    big = ("1" + "0" * 5_000_000, "1." + "0" * 5_000_000, "1e5000000")
    frac = ("1." + "0" * 4_194_295, "1." + "0" * 4_194_294, "-0." + "0" * 5 + "1" * 4_194_290)
    cs = [(dag, 262_144, False), *((v, lim, False) for v in ov)]
    cs += [({"k": [{} for _ in range(3000)], "p": px}, lim, False)]
    cs += [({"k": [{"i": i} for i in range(4096)], "p": px}, lim, False)]
    cs += [({"d": cls("1." + "0" * 2_097_143)}, lim // 2, True) for cls in (D, sub)]
    for pl, lm, sf in cs + [({"d": D(s)}, lim, True) for s in (*big, *frac)]:
        _bounded_none(partial(enc, pl, limit=lm, safe=sf))
    for bad_val in (float("nan"), float("inf")):
        pytest.raises(ValueError, reply, _ENV | {"data": {"x": bad_val}})
    with patch.object(http_routes, "check_deadline", wraps=http_routes.check_deadline) as check:
        for seq in ([1] * 10_000, ["a"] * 10_000, type("SD", (dict,), {})({"xs": [1] * 10_000})):
            check.reset_mock()
            assert enc(seq) is not None and check.call_count >= 30


def test_query_isolation_and_env50(tmp_path: pf.Path) -> None:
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
    env_50 = _ENV | {"data": {"rows": [row | {"key": f"i-{i}"} for i in range(50)]}}
    runs = [_ms(lambda: http_routes._json_reply(env_50)) for _ in range(10)]
    J = pf.json.loads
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
    ms = {"mode": "instruments", "scope": (mc := {"kind": "sector", "value": "Media"})}
    en, _, _, dt = svc._query_impl(p, ms)
    sh_l = len(e_fn({k: v for k, v in dt.items() if k != "rows"}, 4096) or b"")
    assert svc._encode_query(en, ms, dt, e_fn, sh_l + 11) is None
    assert raw(ms, max_bytes=sh_l + 207) is None
    assert not any(k[0] == "r" and k[2] == "B" for k in svc._row_json[(en.revision, en.created_at)])
    assert g({"kind": "sector", "value": "Energy"}) == er and g() == [*er, ("B", "tr-1", "201")]
    assert g(mc) == [("B", "tr-1", "201")]
    svc._row_json[("stale", "ts")] = {"k": b"v"}
    h[0], purge = 2, svc.on_market_history_purged
    purge(h[0])
    assert svc._row_json == {} and svc._traces == {}
    pe = lambda v, m: (h.__setitem__(0, h[0] + 1), purge(h[0]), e_fn(v, m))[2]
    pytest.raises(ss.SnapshotExpired, svc.query_json, p, {"mode": "instruments"}, pe)
    assert svc._row_json == {} and svc._traces == {}
