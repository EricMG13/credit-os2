"""Offline integration checks for the Coverage live snapshot sources."""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio, standing_portfolios
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine.authz import Principal
from react_frontend.coverage_engine.signal_projection import SignalProjectionPublisher
from react_frontend.coverage_engine.snapshot_store import SnapshotExpired, SnapshotKey
from react_frontend.market import Desk, Options

NOW = datetime.fromisoformat("2026-12-05T13:20:00+01:00")
LOCAL = Principal(None, "local_user")


def _record(folder: str, **values: Any) -> runs.Record:
    return runs.Record(folder, "credit_snapshot", folder, "finished", NOW.isoformat(), **values)


def _publish(layout: Layout) -> bytes:
    handoff = """## Findings
### Bottom line
Cash conversion held up.
Basis: internal-evidence

### Key findings
Liquidity improved.

## Next module
Do not index this handoff instruction.
"""
    digest = hashlib.sha256(handoff.encode()).hexdigest()
    output = {"id": "out", "module": "CP-2", "run": "latest", "sha256": digest}
    record = {"issuerKey": "acme", "publicationVerified": True, "assessmentScope": "standard"}
    modules = {"CP-2": {"default": "out", "outputs": ["out"]}}
    latest = dict(record, folder="latest", modules=modules, pathway="credit_snapshot")
    latest["issuerTerms"] = ["Amber Field Lux Sarl"]
    snapshot = {
        "catalogue": {
            "real": [
                {"id": "old", "name": "Acme (ACME US)", "date": "2025-06-30"},
                {"id": "latest", "name": "Acme (ACME US)", "date": "2026-06-30"},
                {"id": "queued", "name": "Hidden", "date": "2026-12-01"},
            ]
        },
        "workspace": {
            "runs": {
                "old": dict(record, folder="old"),
                "latest": latest,
                "queued": {"folder": "queued", "issuerKey": "hidden"},
            },
            "outputs": {"out": output},
            "handoffs": {digest: sections_of(handoff)},
        },
        "activity": {},
        "chips": {},
    }
    path = layout.engine / "library" / "data.js"
    path.parent.mkdir(parents=True)
    layout.state.mkdir()
    runs.save(layout, replace(_record("queued"), status="queued"))
    raw = ("window.CREDIT_OS_DATA=" + json.dumps(snapshot) + ";\n").encode()
    path.write_bytes(raw)
    return raw


def _hash_json(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def test_run_owner_lookup(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    runs.save(layout, _record("owned", account_id=7))
    runs.save(layout, _record("legacy"))
    (layout.state / "broken.json").write_text("{", encoding="utf-8")
    lookup = live.run_owner_lookup(layout)
    assert lookup("owned") == 7
    for folder in ("legacy", "missing", "broken", "", "..", "../owned", "owned\\child"):
        assert lookup(folder) is None


def test_snapshot_key_and_synchronous_history_purge(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    library = hashlib.sha256(_publish(layout)).hexdigest()
    account = Account(7, "tenant", "oid", "A", "a@example.test", None, None, "analyst", NOW, False)
    principal = Principal(account, "account")
    accounts = tmp_path / "accounts"
    accounts.mkdir(mode=0o700)
    watchlists = WatchlistStore(accounts)
    watchlists.create(
        account, {"name": "Desk", "kind": "issuers", "shared": False, "items": ["acme"]}, now=NOW
    )
    holdings = (portfolios.Position(2, figi="SYN01SXS88NT"),)
    stored = portfolios.Portfolio(
        "custom", "Case fund", "custom", None, NOW.astimezone(UTC), (), holdings
    )
    run_file = reference_portfolio.run_store(layout, "latest").save(stored)
    reference_portfolio.run_store(layout, "queued").save(stored)
    desk = Desk(tmp_path, lambda: NOW)
    desk.configure(Options(str(build_rv_book(tmp_path / "rv.xlsx")), enabled=True))
    desk.refresh_due()
    desk.set_aliases([])
    assert SignalProjectionPublisher(tmp_path).publish_candidate(3, {})
    deps = live.LiveDeps(layout, desk, tmp_path, watchlists, clock=lambda: NOW)
    svc, reader = live.make_coverage_service(deps)
    try:
        key = live.build_snapshot_key(deps, principal, reader)
        assert key == SnapshotKey(
            library,
            NOW.isoformat(),
            1,
            0,
            _hash_json(standing_portfolios.listing(layout)),
            (("latest", hashlib.sha256(run_file.read_bytes()).hexdigest()),),
            "empty:3",
            "2026-12-05T12",
            _hash_json(watchlists.list_for(account)),
        )
        rev_1 = svc.meta(principal)["snapshotRevision"]
        detail = svc.issuer(principal, "acme", requested_revision=rev_1)
        assert detail is not None
        row = detail["data"]
        assert row["ratingBucket"] == "B" and row["rv"]["Size"] == "1055"
        trace = row["traceId"]
        assert svc.trace(principal, trace, requested_revision=rev_1) is not None
        assert desk.purge_history() == 1
        assert not svc._traces
        with pytest.raises(SnapshotExpired):
            svc.trace(principal, trace, requested_revision=rev_1)
        assert live.build_snapshot_key(deps, principal, reader).market_history_revision == 1
        members = live.build_live_universe(deps, principal, reader)["portfolioMembers"]
        assert {key: value for key, value in members.items() if key[0] == "run"} == {
            ("run", "latest", "custom"): ["acme"]
        }
    finally:
        reader.close()


def test_empty_and_populated_universe(tmp_path: Path) -> None:
    deps = live.LiveDeps(Layout(tmp_path), signal_root=tmp_path)
    svc, reader = live.make_coverage_service(deps)
    try:
        start = monotonic()
        empty = live.build_live_universe(deps, LOCAL, reader)
        assert monotonic() - start <= 0.25
        assert empty["universe"] == [] and empty["signalState"] == "disconnected"
        disabled = live.build_live_universe(replace(deps, signal_root=None), LOCAL, reader)
        assert disabled["signalState"] == "disabled"
        meta, query = svc.meta(LOCAL), svc.query(LOCAL, {})
        assert meta["schemaVersion"] == query["schemaVersion"] == 2
        assert meta["data"]["totalCount"] == 0 and query["data"]["rows"] == []
        _publish(deps.layout)
        news = {"acme": {"count7d": 1, "stories": [{"title": "Credit update"}]}}
        assert SignalProjectionPublisher(tmp_path).publish_candidate(7, {"news": news})
        data = live.build_live_universe(deps, LOCAL, reader)
        (row,) = data["universe"]
        assert (row["name"], row["runFolder"], row["runState"]) == ("Acme", "latest", "Delivered")
        assert row["qualitativeText"] == "Cash conversion held up.\nLiquidity improved."
        assert data["signalState"] == "ok" and data["signalGeneration"] == 7
        assert data["signalStories"] == news and row["completeness"]["signal"]
    finally:
        reader.close()
