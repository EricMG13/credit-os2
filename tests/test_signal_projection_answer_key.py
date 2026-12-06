"""Independent frozen answer key for PR 2C-1a: Signal Projection & Pinned Identities."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from deploy_workflow import market_file, rv_book, rv_matching
from deploy_workflow.rv_book import RvBookRead, RvRow, RvValue, TabRead
from react_frontend import market
from react_frontend.coverage_engine import signal_projection as sp


def _book(as_of: date, rows: tuple[RvRow, ...]) -> RvBookRead:
    now = datetime(as_of.year, as_of.month, as_of.day, 10, 0, tzinfo=UTC)
    hdrs = {c: c for c in (*rows[0].values.keys(),)}
    tab = TabRead("Universe", "read", rows, hdrs, False, now, (), (), (), rv_book.TAB_KIND_UNIVERSE)
    return RvBookRead(now, (tab,), rv_book.SCHEMA_TWO_TAB_V2, as_of, "workbook_cell")


def _row(line: int, borrower: str, **f: str) -> RvRow:
    vals = {
        "Borrower Name": RvValue(borrower),
        "Currency": RvValue("USD"),
        "Ranking": RvValue(f.get("ranking", "1L")),
        "FIGI": RvValue(f.get("figi") or None),
        "Bloomberg": RvValue(f.get("bbg") or None),
        "Mid 3Y DM": RvValue(Decimal(f.get("dm", "420"))),
        "Quote Date": RvValue(f.get("quote", "2026-12-05")),
    }
    return RvRow("Universe", line, vals)


def test_r5b_monotonic_generation_guard_and_disk_seed(tmp_path: Path) -> None:
    pub = sp.SignalProjectionPublisher(tmp_path)
    assert pub.publish_candidate(2, {"news": {"k1": {"count7d": 1}}, "identities": []}) is True
    assert pub.publish_candidate(1, {"news": {"k1": {"count7d": 99}}, "identities": []}) is False
    assert pub.publish_candidate(2, {"news": {"k1": {"count7d": 77}}, "identities": []}) is False
    assert sp.SignalProjectionPublisher(tmp_path).next_generation() == 3
    reader = sp.SignalProjectionReader()
    try:
        res = reader.read(sp.projection_path(tmp_path))
        assert res.state == "ok" and res.projection is not None
        assert res.projection.generation == 2
        assert res.projection.news_by_library_key["k1"]["count7d"] == 1
    finally:
        reader.close()


def test_fresh_work_pc_disconnected_and_disabled_zero_touch(tmp_path: Path) -> None:
    reader = sp.SignalProjectionReader()
    try:
        assert reader.read(sp.projection_path(tmp_path), enabled=False).state == "disabled"
        missing = reader.read(sp.projection_path(tmp_path), enabled=True)
        assert missing.state == "disconnected" and missing.projection is None
        assert not (tmp_path / "signal").exists() and not sp.projection_path(tmp_path).exists()
    finally:
        reader.close()


def test_deadline_250ms_with_stalled_worker_and_clean_close(tmp_path: Path) -> None:
    pub = sp.SignalProjectionPublisher(tmp_path)
    assert pub.publish_candidate(1, {"news": {"k1": {"count7d": 2}}, "identities": []}) is True
    release = threading.Event()

    def _blocked(_path: Path) -> sp.SignalProjection | None:
        release.wait(1.0)
        return None

    cold, warm = sp.SignalProjectionReader(), sp.SignalProjectionReader()
    try:
        t0 = time.monotonic()
        c_res = cold.read(sp.projection_path(tmp_path), reader_fn=_blocked)
        assert (time.monotonic() - t0) <= 0.250 and c_res.state == "locked"
        assert warm.read(sp.projection_path(tmp_path)).state == "ok"
        t1 = time.monotonic()
        s_res = warm.read(sp.projection_path(tmp_path), reader_fn=_blocked)
        assert (time.monotonic() - t1) <= 0.250 and s_res.state == "stale"
        assert s_res.projection is not None and s_res.projection.generation == 1
        tc = time.monotonic()
        warm.close()
        cold.close()
        assert (time.monotonic() - tc) <= 0.100
    finally:
        release.set()


def test_c3_pinned_identity_rv_matching_parity_during_signal_outage(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    desk = market.Desk(root)
    assert (
        desk.pinned_signal_identities() == () and not (root / "_engine" / "market.sqlite").exists()
    )
    ident = {
        "library_key": "k1",
        "name": "Signal Alias Holdco",
        "cik": "0001234567",
        "aliases": ["Other"],
    }
    assert sp.SignalProjectionPublisher(root).publish_candidate(
        1, {"news": {}, "identities": [ident]}
    )
    publication = {
        "catalogue": {
            "real": [
                {"id": "r1", "name": "Alpha", "cik": "", "ticker": ""},
                {"id": "r2", "name": "Other", "cik": "", "ticker": ""},
            ]
        },
        "workspace": {
            "runs": {
                "a": {"folder": "r1", "issuerKey": "k1", "issuer": "Alpha"},
                "b": {"folder": "r2", "issuerKey": "k2", "issuer": "Other"},
            }
        },
    }
    book = _book(date(2026, 12, 5), (_row(2, "Signal Alias Holdco", figi="BBG000BLNNH6"),))
    reader, release, ppath = (
        sp.SignalProjectionReader(),
        threading.Event(),
        sp.projection_path(root),
    )
    try:
        healthy = sp.issuer_identities_with_pin(
            publication,
            signal_root=None,
            market_desk=desk,
            signal_reader=reader,
            projection_path=ppath,
        )
        with sqlite3.connect(root / "_engine" / "market.sqlite") as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        m_ok = rv_matching.match_issuers(book.issuer_rows(), market.rv_issuers(healthy), (), {})
        assert m_ok.issuers["k1"].matched_by is not None and m_ok.issuers["k2"].matched_by is None
        ppath.unlink()
        out_reader = sp.SignalProjectionReader()
        try:
            t0 = time.monotonic()
            outage = sp.issuer_identities_with_pin(
                publication,
                signal_root=None,
                market_desk=desk,
                signal_reader=out_reader,
                projection_path=ppath,
                reader_fn=lambda _p: (release.wait(1.0), None)[1],
            )
            assert (time.monotonic() - t0) <= 0.250
        finally:
            out_reader.close()
        assert (
            rv_matching.match_issuers(book.issuer_rows(), market.rv_issuers(outage), (), {}) == m_ok
        )
        assert any(isinstance(i, market_file.MarketIssuer) and i.key == "k1" for i in outage)
        assert isinstance(sp.PinnedSignalIdentity("k1", "A", "", ()), sp.PinnedSignalIdentity)
    finally:
        release.set()
        reader.close()
        desk.close()
