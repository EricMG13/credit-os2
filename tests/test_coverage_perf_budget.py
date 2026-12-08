"""Performance budget & admission tests for Coverage v2 (Spec §4.3 L166-L170)."""

import gc
import statistics
import sys
import threading
import time
import tracemalloc
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from typing import Any
from unittest.mock import patch

import coverage_perf_fixtures as pf
import pytest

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
