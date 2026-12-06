"""Round-3 causal regression tests for CoverageService (H3, Low #2, Medium M2)."""

from typing import Any

from react_frontend.coverage_engine import authz, service, snapshot_store


def test_service_round3_trace_isolation_observed_and_compare() -> None:
    log: list[str] = []

    class _Auth(authz.CoverageAuthorizer):
        def authorize_query_request(self, p: authz.Principal, s: Any, r: Any) -> None:
            log.append("authz")
            super().authorize_query_request(p, s, r)

    class _Obs(list[dict[str, int]]):
        def __deepcopy__(self, _memo: object) -> Any:
            raise RuntimeError("deepcopy")

        def __getitem__(self, idx: Any) -> Any:
            log.append("getitem")
            return super().__getitem__(idx)

    tr = [{"key": f"tr-{i}", "rv": {"Mid": i}, "units": {"rv.Mid": "bps"}} for i in (1, 2)]
    a = {"key": "A", "currency": "USD", "rec": {"valuation_score": 3}, "tranches": tr}
    src: dict[str, Any] = {"t": {"formula": "f", "operands": [{"v": 1}]}}
    src["o"] = {"formula": "f", "operands": _Obs([{"v": 1}])}
    prin = authz.Principal(None, "local_user")
    svc = service.CoverageService(
        ring=snapshot_store.SnapshotRing(history_revision_fn=lambda: 1),
        authorizer=_Auth(None),
        key_builder=lambda _p: snapshot_store.SnapshotKey("l", None, 1, 1, "s", (), "g", "d", "w"),
        universe_builder=lambda _p: {"universe": [a, {"key": "B"}], "traces": src},
    )
    rev = svc.meta(prin)["snapshotRevision"]
    src["t"]["operands"][0]["v"], _ = 9, src["t"]["operands"].append({"v": 2})
    src["t"]["operands"] = [99]
    assert svc.trace(prin, "t", requested_revision=rev)["data"]["operands"] == [{"v": 1}]
    assert svc.trace(prin, "o", requested_revision=rev)["data"]["operands"] == [{"v": 1}]
    assert log[-3:] == ["authz", "authz", "getitem"]
    p1 = {"mode": "instruments", "ids": ["tr-1", "tr-2"], "benchmarkId": "tr-1"}
    c0, c1 = svc.compare(prin, p1)["data"]["columns"]
    assert (c0["key"], c1["key"], c1["deltaVsBenchmark"]) == ("tr-1", "tr-2", {"rv.Mid": "1"})
    p2 = {"ids": ["A", "B"], "benchmarkId": "B", "recommendationReference": {"kind": "none"}}
    col0 = svc.compare(prin, p2)["data"]["columns"][0]
    assert "rec" not in col0 and col0["deltaVsBenchmark"] == {}


def test_compare_refuses_a_key_shared_by_two_instruments_rather_than_keep_the_last() -> None:
    import pytest

    twin = [{"key": "figi:X", "rv": {"Mid": i}} for i in (1, 2)]
    a = {"key": "A", "currency": "USD", "tranches": [*twin, {"key": "figi:Y", "rv": {"Mid": 3}}]}
    svc = service.CoverageService(
        ring=snapshot_store.SnapshotRing(history_revision_fn=lambda: 1),
        authorizer=authz.CoverageAuthorizer(None),
        key_builder=lambda _p: snapshot_store.SnapshotKey("l", None, 1, 1, "s", (), "g", "d", "w"),
        universe_builder=lambda _p: {"universe": [a], "traces": {}},
    )
    prin = authz.Principal(None, "local_user")
    with pytest.raises(ValueError, match="figi:X is not unique"):
        svc.compare(prin, {"mode": "instruments", "ids": ["figi:X", "figi:Y"]})
    (column,) = svc.compare(prin, {"mode": "instruments", "ids": ["figi:Y"]})["data"]["columns"]
    assert column["key"] == "figi:Y"
