"""Round-3 causal regression tests for CoverageService (H3, Low #2, Medium M2)."""

import threading
from contextlib import closing
from typing import Any

import pytest

from deploy_workflow.http_base import AdmissionBusy, AdmissionGate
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


def test_query_reuses_snapshot_completed_after_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    from deploy_workflow import http_base

    caller = threading.get_ident()
    caller_time = worker_time = 0.0
    build_count = 0

    def controlled_clock() -> float:
        return caller_time if threading.get_ident() == caller else worker_time

    def build_universe(_principal: authz.Principal) -> dict[str, Any]:
        nonlocal build_count, worker_time
        build_count += 1
        worker_time = 2.0
        return {"universe": [{"key": "issuer"}]}

    key = snapshot_store.SnapshotKey("l", None, 1, 1, "s", (), "g", "d", "w")
    svc = service.CoverageService(
        ring=snapshot_store.SnapshotRing(history_revision_fn=lambda: 1),
        authorizer=authz.CoverageAuthorizer(None),
        key_builder=lambda _p: key,
        universe_builder=build_universe,
    )
    principal = authz.Principal(None, "local_user")
    monkeypatch.setattr(http_base, "monotonic", controlled_clock)
    with closing(AdmissionGate(1, 0, 1.0)) as gate:
        with pytest.raises(AdmissionBusy):
            gate.run(lambda: svc.query(principal, {}))
        caller_time = worker_time
        answer = gate.run(lambda: svc.query(principal, {}))

    assert [row["key"] for row in answer["data"]["rows"]] == ["issuer"]
    assert build_count == 1


def test_query_stops_projecting_after_503(monkeypatch: pytest.MonkeyPatch) -> None:
    seen, timed_out, done = 0, threading.Event(), threading.Event()
    orig = service.project.recommended

    def spy(row: Any, ref: Any, instruments: bool = False) -> Any:
        nonlocal seen
        if (seen := seen + 1) == 1:
            timed_out.wait(timeout=2)
        return orig(row, ref, instruments)

    monkeypatch.setattr(service.project, "recommended", spy)
    ring = snapshot_store.SnapshotRing(history_revision_fn=lambda: 1)
    key = snapshot_store.SnapshotKey("l", None, 1, 1, "s", (), "g", "d", "w")
    svc = service.CoverageService(
        ring=ring,
        authorizer=authz.CoverageAuthorizer(None),
        key_builder=lambda _p: key,
        universe_builder=lambda _p: {"universe": [{"key": f"K{i}"} for i in range(12)]},
    )

    def run() -> Any:
        try:
            return svc.query(authz.Principal(None, "local_user"), {})
        finally:
            done.set()

    with closing(AdmissionGate(1, 0, 0.02)) as gate:
        with pytest.raises(AdmissionBusy):
            gate.run(run)
        timed_out.set()
        assert done.wait(timeout=2) and seen == 1 and not ring._responses


def test_instrument_deadline_does_not_cache_partial_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deploy_workflow import http_base
    from react_frontend.coverage_engine import service_projections

    issuer = {
        "key": "issuer",
        "tranches": [
            {"key": "leg-1", "rv": {"mid_3y_dm": 450}},
            {"key": "leg-2", "rv": {"mid_3y_dm": 500}},
        ],
    }
    ring = snapshot_store.SnapshotRing(history_revision_fn=lambda: 1)
    key = snapshot_store.SnapshotKey("l", None, 1, 1, "s", (), "g", "d", "w")
    svc = service.CoverageService(
        ring=ring,
        authorizer=authz.CoverageAuthorizer(None),
        key_builder=lambda _p: key,
        universe_builder=lambda _p: {"universe": [issuer]},
    )
    actual_clock = http_base.monotonic
    deadline = actual_clock() + 5
    expired = False
    expired_worker: int | None = None
    projected: list[str] = []
    original_check = service_projections.check_deadline
    original_recommended = service_projections.recommended

    def controlled_clock() -> float:
        if expired and threading.get_ident() == expired_worker:
            return deadline + 1
        return actual_clock()

    def advance_after_first_leg_check() -> None:
        nonlocal expired, expired_worker
        original_check()
        if not expired:
            expired = True
            expired_worker = threading.get_ident()

    def observe_leg_projection(row: Any, ref: Any, instruments: bool = False) -> Any:
        if row.get("key") in ("leg-1", "leg-2"):
            projected.append(row["key"])
        return original_recommended(row, ref, instruments)

    monkeypatch.setattr(http_base, "monotonic", controlled_clock)
    monkeypatch.setattr(service_projections, "check_deadline", advance_after_first_leg_check)
    monkeypatch.setattr(service_projections, "recommended", observe_leg_projection)
    with closing(AdmissionGate(1, 0, 1.0)) as gate:
        with pytest.raises(AdmissionBusy):
            gate.run(
                lambda: svc.query(authz.Principal(None, "local_user"), {"mode": "instruments"})
            )
        assert gate.active == 0
    assert projected == ["leg-1"]
    assert not ring._responses

    monkeypatch.setattr(http_base, "monotonic", actual_clock)
    monkeypatch.setattr(service_projections, "check_deadline", original_check)
    monkeypatch.setattr(service_projections, "recommended", original_recommended)
    answer = svc.query(authz.Principal(None, "local_user"), {"mode": "instruments"})
    rows = answer["data"]["rows"]
    assert [(row["key"], row["rv"]["mid_3y_dm"]) for row in rows] == [
        ("leg-1", 450),
        ("leg-2", 500),
    ]
    assert len(ring._responses) == 1


def test_compare_refuses_a_key_shared_by_two_instruments_rather_than_keep_the_last() -> None:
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
