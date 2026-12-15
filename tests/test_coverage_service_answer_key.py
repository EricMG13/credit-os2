"""Independent frozen answer key for PR 2E-1a: CoverageService and formula-safe CSV export."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import account as value_account

from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from react_frontend.coverage_engine import csv_export
from react_frontend.coverage_engine.authz import AuthzDenied, CoverageAuthorizer, Principal
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.coverage_engine.snapshot_store import (
    SnapshotExpired,
    SnapshotKey,
    SnapshotRing,
)


def _acct(acct_id: int, role: str = "analyst") -> Account:
    ts = datetime(2026, 12, 1, tzinfo=UTC)
    return value_account(
        acct_id,
        f"User {acct_id}",
        f"u{acct_id}@desk.test",
        role,
        tenant_id="t1",
        object_id=f"oid-{acct_id}",
        created_at=ts,
    )


def _universe() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx in range(51):
        name = "=CMD()" if idx == 0 else ("  =CMD()" if idx == 1 else f"Issuer {idx:02d}")
        sector = "Communications" if idx % 2 == 0 else "Healthcare"
        rows.append(
            {
                "key": f"iss-{idx:02d}",
                "name": name,
                "runState": "Delivered",
                "runSector": sector,
                "pathway": "full",
                "ratingRank": 15 if idx % 2 == 0 else 16,
                "ratingBucket": "B",
                "ratingMoodys": "B2",
                "ratingSp": "B",
                "ratingFitch": "B",
                "currency": "USD",
                "assetClass": "Loan",
                "taxonomy": {"l1": sector, "l2": "Telecom", "desk_group": "Core HY"},
                "cp1": {
                    "ratio": {"net_leverage": Decimal(3 + idx % 5), "gross_margin": Decimal(45)},
                    "series": {
                        "net_leverage": [
                            {"period": "FY23", "value": Decimal(0 if idx == 0 else 4)},
                            {"period": "FY24", "value": Decimal(5)},
                            {"period": "FY25", "value": Decimal(10)},
                        ]
                    },
                },
                "rv": {
                    "mid_3y_dm": Decimal(300 + idx),
                    "bloomberg": f"LN{idx:05d}",
                    "figi": f"BBG00000{idx:04d}",
                },
                "completeness": {"report": True, "market": True},
                "qualitativeText": f"Issuer {idx:02d} stable cash flow.",
                "traceId": "trace-cohort-51",
            }
        )
    return rows


def _make_service(
    tmp_path: Path,
) -> tuple[CoverageService, WatchlistStore, dict[str, int], dict[str, Any]]:
    accounts_dir = tmp_path / "accounts"
    accounts_dir.mkdir(mode=0o700)
    store = WatchlistStore(accounts_dir)
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    user_a, user_b, admin = _acct(1), _acct(2), _acct(3, "admin")
    priv_wl = store.create(
        user_a,
        {"name": "A Private", "kind": "issuers", "shared": False, "items": ["iss-00", "iss-01"]},
        now=now,
    )
    shared_wl = store.create(
        user_a,
        {"name": "Desk List", "kind": "issuers", "shared": True, "items": ["iss-00", "iss-02"]},
        now=now,
    )
    hist_rev = {"v": 1}
    ring = SnapshotRing(history_revision_fn=lambda: hist_rev["v"])
    authz = CoverageAuthorizer(
        store, run_owner_lookup=lambda folder: 1 if folder == "run-a-private" else None
    )
    universe = _universe()

    def key_for(p: Principal) -> SnapshotKey:
        wid = p.account.id if p.account else 0
        return SnapshotKey(
            "lib-1",
            "2026-12-05T12:00:00Z",
            1,
            hist_rev["v"],
            "st-1",
            (("run-a-private", "rp-1"),),
            "sig-1",
            "2026-12-05T12",
            f"wl-{wid}",
        )

    svc = CoverageService(
        ring=ring,
        authorizer=authz,
        key_builder=key_for,
        universe_builder=lambda _p: {
            "universe": universe,
            "rvLoaded": True,
            "signalState": "ok",
            "periods": ["FY23", "FY24", "FY25"],
            "portfolios": [{"scope": "standing", "key": "CLO", "label": "CLO"}],
            "recReferences": [{"kind": "standing", "key": "CLO", "label": "CLO"}],
            "traces": {
                "trace-cohort-51": {
                    "formula": "median(net_leverage)",
                    "operands": [{"issuer": f"iss-{j:02d}", "value": str(j)} for j in range(51)],
                }
            },
        },
        watchlist_store=store,
        clock=lambda: datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
    )
    ctx = {
        "p_a": Principal(user_a, "account"),
        "p_b": Principal(user_b, "account"),
        "p_admin": Principal(admin, "account"),
        "priv_wl": priv_wl,
        "shared_wl": shared_wl,
    }
    return svc, store, hist_rev, ctx


def test_csv_formula_neutralization_and_hard_caps() -> None:
    raw = csv_export.build_csv_bytes(
        ["Issuer", "CapEx", "Notes"],
        [
            ["=CMD()", Decimal(-165), "  =HYPERLINK('x')"],
            ["+1+1", Decimal("25.50"), "\t=SUM(A1)"],
            ["-2+3", Decimal(0), "\r+1"],
            ["@SUM(A1)", Decimal(10), "Safe text"],
        ],
        numeric_columns={1},
    )
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
    assert rows[0] == ["Issuer", "CapEx", "Notes"]
    assert rows[1] == ["'=CMD()", "-165", "'  =HYPERLINK('x')"]
    assert rows[2] == ["'+1+1", "25.50", "'\t=SUM(A1)"]
    assert rows[3] == ["'-2+3", "0", "'\r+1"]
    assert rows[4] == ["'@SUM(A1)", "10", "Safe text"]

    with pytest.raises(csv_export.ExportTooLarge):
        csv_export.build_csv_bytes(["A"], [["x"] for _ in range(10_001)])

    with pytest.raises(csv_export.ExportTooLarge):
        csv_export.build_csv_bytes(["Big"], [["A" * 2000] for _ in range(4_500)])


def test_service_meta_query_idor_and_purge_eviction(tmp_path: Path) -> None:
    svc, _store, hist_rev, ctx = _make_service(tmp_path)
    p_a, p_b, p_admin = ctx["p_a"], ctx["p_b"], ctx["p_admin"]
    priv_id, shared_id = ctx["priv_wl"]["id"], ctx["shared_wl"]["id"]

    meta_a = svc.meta(p_a)
    rev_1 = meta_a["snapshotRevision"]
    assert meta_a["schemaVersion"] == 2 and rev_1
    assert meta_a["data"]["rvLoaded"] is True and meta_a["data"]["signalState"] == "ok"
    assert meta_a["data"]["totalCount"] == 51
    assert "Communications" in meta_a["data"]["taxonomy"]["l1"]

    res_a = svc.query(
        p_a,
        {
            "snapshotRevision": rev_1,
            "scope": {"kind": "watchlist", "watchlistId": priv_id},
            "recommendationReference": {"kind": "none"},
            "page": {"offset": 0, "limit": 50},
        },
    )
    assert res_a["schemaVersion"] == 2 and res_a["data"]["totalCount"] == 2
    assert {r["key"] for r in res_a["data"]["rows"]} == {"iss-00", "iss-01"}

    for intruder in (p_b, p_admin):
        with pytest.raises(AuthzDenied) as err_wl:
            svc.query(
                intruder,
                {
                    "scope": {"kind": "watchlist", "watchlistId": priv_id},
                    "recommendationReference": {"kind": "none"},
                },
            )
        assert err_wl.value.status in (403, 404)
        with pytest.raises(AuthzDenied) as err_ref:
            svc.issuer(
                intruder,
                "iss-00",
                scope={"kind": "all"},
                rec_ref={"kind": "run", "key": "fund1", "runFolder": "run-a-private"},
            )
        assert err_ref.value.status in (403, 404)

    res_b = svc.query(
        p_b,
        {
            "scope": {"kind": "watchlist", "watchlistId": shared_id},
            "recommendationReference": {"kind": "none"},
        },
    )
    assert {r["key"] for r in res_b["data"]["rows"]} == {"iss-00", "iss-02"}

    page1 = svc.trace(p_a, "trace-cohort-51", requested_revision=rev_1, offset=0, limit=50)
    page2 = svc.trace(p_a, "trace-cohort-51", requested_revision=rev_1, offset=50, limit=50)
    assert page1 is not None and page2 is not None
    assert page1["data"]["totalOperands"] == 51 and len(page1["data"]["operands"]) == 50
    assert len(page2["data"]["operands"]) == 1

    hist_rev["v"] = 2
    svc.on_market_history_purged(2)
    with pytest.raises(SnapshotExpired):
        svc.trace(p_a, "trace-cohort-51", requested_revision=rev_1, offset=0, limit=50)


def test_service_series_compare_and_csv_export(tmp_path: Path) -> None:
    svc, _store, _hist_rev, ctx = _make_service(tmp_path)
    p_a, priv_id = ctx["p_a"], ctx["priv_wl"]["id"]

    with pytest.raises(ValueError, match="entities"):
        svc.series(
            p_a, {"entities": [f"iss-{i:02d}" for i in range(21)], "metrics": ["net_leverage"]}
        )

    ser = svc.series(
        p_a,
        {
            "entities": ["iss-00", "iss-01"],
            "metrics": ["net_leverage"],
            "transform": "indexed_100",
            "anchorPeriod": "FY23",
        },
    )
    assert ser["schemaVersion"] == 2
    by_ent = {s["entity"]: s for s in ser["data"]["series"]}
    assert by_ent["iss-00"]["excludedFromTransform"] is True
    assert by_ent["iss-01"]["transformedValues"] == ["100.00", "125.00", "250.00"]

    with pytest.raises(ValueError, match="compare"):
        svc.compare(p_a, {"ids": [f"iss-{i:02d}" for i in range(7)]})
    cmp_res = svc.compare(p_a, {"ids": ["iss-00", "iss-01"], "benchmarkId": "iss-00"})
    assert cmp_res["schemaVersion"] == 2 and len(cmp_res["data"]["columns"]) == 2
    assert cmp_res["data"]["benchmarkId"] == "iss-00"

    csv_issuers, _ = svc.export_csv(
        p_a,
        {
            "mode": "issuers",
            "scope": {"kind": "watchlist", "watchlistId": priv_id},
            "columns": ["issuer.name", "rv.bloomberg", "rv.figi"],
        },
    )
    txt_issuers = csv_issuers.decode("utf-8")
    assert "'=CMD()" in txt_issuers and "'  =CMD()" in txt_issuers
    assert "LN00000" not in txt_issuers and "BBG000000000" not in txt_issuers

    csv_inst, _ = svc.export_csv(
        p_a,
        {
            "mode": "instruments",
            "scope": {"kind": "watchlist", "watchlistId": priv_id},
            "columns": ["issuer.name", "rv.bloomberg", "rv.figi"],
        },
    )
    txt_inst = csv_inst.decode("utf-8")
    assert "LN00000" in txt_inst and "BBG000000000" in txt_inst
