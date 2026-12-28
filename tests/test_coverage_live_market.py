import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from test_coverage_live_builder import _service
from test_coverage_service_answer_key import _acct
from test_live_builder import LOCAL, NOW
from test_market_history_answer_key import _book, _row

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.rv_book import RvValue
from react_frontend import market_history
from react_frontend.coverage_engine import live_market
from react_frontend.coverage_engine.authz import Principal

DM = "Mid 3Y DM"


def test_rv_history_respects_instrument_watchlist(tmp_path: Path) -> None:
    store, account = WatchlistStore(tmp_path), _acct(1)
    items = ["loan-1", "loan-2"]
    issuer = {"key": "alpha", "tranches": [{"key": key} for key in items]}
    spec = {"name": "Loans", "kind": "instruments", "shared": False, "items": items[:1]}
    saved = store.create(account, spec, now=NOW)
    history = [{"id": k, "instrumentId": k, "entity": "alpha"} for k in items]
    svc = _service([issuer], store, rvHistory={DM: history})
    scope = {"kind": "watchlist", "watchlistId": saved["id"]}
    payload = {"entities": ["alpha"], "rvOverlay": DM, "scope": scope}
    data = svc.series(Principal(account, "account"), payload)["data"]
    assert [entry["id"] for entry in data["rvHistory"]] == ["loan-1"]


@pytest.fixture
def stored_history():
    owners = {}
    with closing(sqlite3.connect(":memory:")) as db:
        for sql in market_history.HISTORY_TABLES:
            db.execute(sql)
        day = "2026-12-05"
        db.execute("INSERT INTO rv_snapshots VALUES (?, 'workbook_cell', 'x', 'x', 'x')", (day,))
        for i, value in enumerate((300, 450), 1):
            key = f"figi:BBG000ALPHA{i}"
            owners[key] = "alpha", "Alpha", f"loan-{i}"
            row = (day, key, "figi", "Alpha", "Alpha", "USD", None, None)
            db.execute(market_history._INS_INSTR, (*row, f'{{"{DM}":{value}}}', "sig", day, 1))
        index = (day, "index_id_conflict:0", "Index A", "a", "USD")
        db.execute(market_history._INS_INDEX, (*index, "Ambiguous identity", '{"3Y DM":250}', day))
        db.commit()
        return live_market._stored_series(db, owners)


def test_rv_history_distinguishes_tranches_and_reports_ambiguity(stored_history: dict) -> None:
    items = stored_history[DM]
    assert len({item["label"] for item in items}) == 2
    assert all("BBG000ALPHA" not in item["label"] for item in items)
    assert sorted(item["points"][0]["value"] for item in items) == [300, 450]
    reply = _service([], rvHistory=stored_history).series(LOCAL, {"rvOverlay": "Index Statistics"})
    assert not reply["data"]["rvHistory"]
    assert any("ambiguous" in w.lower() and "withheld" in w.lower() for w in reply["warnings"])


def test_same_day_conflicting_bids_warn_when_withheld() -> None:
    figi = "BBG000ALPHA1"
    alpha = _row(3, "Alpha", "300", figi=figi)
    rows = tuple(
        replace(alpha, line=line, values=dict(alpha.values, Bid=RvValue(Decimal(bid))))
        for line, bid in [(2, "96"), (3, "98"), (4, "90")]
    )
    with closing(sqlite3.connect(":memory:")) as db:
        market_history.ensure_history_schema(db)
        dec4, dec5 = date(2026, 12, 4), date(2026, 12, 5)
        warning = "Ambiguous RV instrument history rows were withheld."
        for day, snapshot, expected, warnings in (
            (dec4, rows[:1], [("2026-12-04", "96")], []),
            (dec5, rows[1:], [("2026-12-04", "96")], [warning]),
            (dec5, rows[1:2], [("2026-12-04", "96"), ("2026-12-05", "98")], []),
        ):
            assert market_history.record_snapshot(db, _book(day, NOW, snapshot))
            db.commit()
            owners = {f"figi:{figi}": ("alpha", "Alpha", "loan-1")}
            history = live_market._stored_series(db, owners)
            db.commit()
            svc = _service([{"key": "alpha"}], rvHistory=history)
            reply = svc.series(LOCAL, {"entities": ["alpha"], "rvOverlay": "Bid"})
            (series,) = reply["data"]["rvHistory"]
            assert [(p["date"], p["value"]) for p in series["points"]] == expected
            assert reply["warnings"] == warnings


def test_run_stores_caches_shared_runs_root_symlink_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout(tmp_path)
    runs_root = reference_portfolio.standing_root(layout) / "runs"
    workspace = {
        "runs": {
            **{f"k{i:02d}": {"folder": f"run-{i:02d}"} for i in range(24)},
            "bad": {"folder": "../escape"},
        }
    }

    symlink_calls = 0
    real_is_symlink = Path.is_symlink

    def spy_is_symlink(self: Path) -> bool:
        nonlocal symlink_calls
        symlink_calls += 1
        return real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", spy_is_symlink)

    # When runs_root does not exist, run_stores short-circuits with minimal symlink checks.
    assert list(live_market.run_stores(layout, workspace)) == []
    assert symlink_calls == 0

    runs_root.mkdir(parents=True)
    expected_folders: list[str] = []
    for i in range(24):
        folder = f"run-{i:02d}"
        store_dir = runs_root / folder
        store_dir.mkdir()
        if i % 4 == 0:
            (store_dir / f"{reference_portfolio.KEY}.json").write_text('{"schema": 1}')
            expected_folders.append(folder)

    symlink_calls = 0
    found = [(folder, store.root) for folder, store in live_market.run_stores(layout, workspace)]
    assert found == [(folder, runs_root / folder) for folder in expected_folders]
    # 3 ancestor checks (_engine, reference_portfolios, runs) + 24 child checks = 27 (vs 96).
    assert symlink_calls <= 3 + 24


def test_run_stores_refuses_symlinks_on_ancestor_and_child_and_falls_back_on_monkeypatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    (outside / "run-01").mkdir(parents=True)
    (outside / "run-01" / f"{reference_portfolio.KEY}.json").write_text('{"schema": 1}')

    # 1. Symlinked _engine/reference_portfolios/runs and symlinked parent ancestor are refused.
    ws1 = tmp_path / "ws1"
    layout1 = Layout(ws1)
    standing1 = reference_portfolio.standing_root(layout1)
    standing1.mkdir(parents=True)
    (standing1 / "runs").symlink_to(outside)
    workspace = {"runs": {"k1": {"folder": "run-01"}, "k2": {"folder": "run-02"}}}
    assert list(live_market.run_stores(layout1, workspace)) == []

    ws1b = tmp_path / "ws1b"
    layout1b = Layout(ws1b)
    (outside_ref := tmp_path / "outside_ref" / "runs" / "run-01").mkdir(parents=True)
    (outside_ref / f"{reference_portfolio.KEY}.json").write_text('{"schema": 1}')
    layout1b.engine.mkdir(parents=True)
    reference_portfolio.standing_root(layout1b).symlink_to(tmp_path / "outside_ref")
    assert list(live_market.run_stores(layout1b, workspace)) == []

    # 2. Real runs_root with one real child and one symlinked child folder.
    ws2 = tmp_path / "ws2"
    layout2 = Layout(ws2)
    runs_root2 = reference_portfolio.standing_root(layout2) / "runs"
    (runs_root2 / "run-01").mkdir(parents=True)
    (runs_root2 / "run-01" / f"{reference_portfolio.KEY}.json").write_text('{"schema": 1}')
    (runs_root2 / "run-02").symlink_to(outside / "run-01")
    found = [folder for folder, _ in live_market.run_stores(layout2, workspace)]
    assert found == ["run-01"]

    # 3. Monkeypatched run_store returning a non-runs_root parent falls back to full _has_symlink.
    alt_root = layout2.root / "alt_runs"
    (alt_root / "run-01").mkdir(parents=True)
    (alt_root / "run-01" / f"{reference_portfolio.KEY}.json").write_text('{"schema": 1}')
    (alt_root / "run-02").symlink_to(outside / "run-01")
    monkeypatch.setattr(
        reference_portfolio,
        "run_store",
        lambda _layout, folder: live_market.portfolios.Store(alt_root / folder),
    )
    fallback_found = [folder for folder, _ in live_market.run_stores(layout2, workspace)]
    assert fallback_found == ["run-01"]
