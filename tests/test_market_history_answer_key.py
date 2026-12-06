"""Frozen independent answer key for PR 1D: Additive Daily Deduplicated RV Book Snapshot History
in `_engine/market.sqlite` (`react_frontend/market_history.py` + `react_frontend/market.py`).

Derived from `docs/superpowers/specs/2026-12-05-coverage-workbench.md` (§3.3, §7 #5, §8 PR 1D).
Expected values are hand-computed independently of code. Implementer MUST NOT edit this file."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from deploy_workflow.rv_book import (
    SCHEMA_TWO_TAB_V2,
    TAB_KIND_INDEX,
    TAB_KIND_UNIVERSE,
    Block,
    RvBookRead,
    RvRow,
    RvValue,
    TabRead,
)


def _row(line: int, borrower: str, dm: str, **extra: Any) -> RvRow:
    vals: dict[str, RvValue] = {
        "Borrower Name": RvValue(borrower),
        "Company": RvValue(borrower),
        "Currency": RvValue(extra.get("ccy", "USD")),
        "Loan Type": RvValue("TLB"),
        "Ranking": RvValue("1L"),
        "Maturity": RvValue(date(2030, 6, 15)),
        "Mid 3Y DM": RvValue(Decimal(dm)),
    }
    if figi := extra.get("figi"):
        vals["FIGI"] = RvValue(figi)
    if rating := extra.get("rating"):
        vals["Composite Rating"] = RvValue(rating)
    if qdate := extra.get("qdate"):
        vals["Quote Date"] = RvValue(qdate)
    return RvRow("Universe", line, vals)


def _book(
    as_of: date | None,
    read_at: datetime,
    rows: tuple[RvRow, ...],
    *,
    indices: tuple[dict[str, RvValue], ...] = (),
    date_source: str = "header",
) -> RvBookRead:
    tabs: list[TabRead] = [
        TabRead("Universe", "ok", rows, {}, False, read_at, (), (), (), TAB_KIND_UNIVERSE)
    ]
    if indices:
        hdrs = ("Index", "Index ID", "Currency", "3Y DM")
        blk = Block("Index Statistics", 2, hdrs, {}, (), indices)
        tabs.append(
            TabRead(
                "Index Statistics", "ok", (), {}, False, read_at, (), (blk,), (), TAB_KIND_INDEX
            )
        )
    src = "header" if date_source == "header" else "read_time"
    return RvBookRead(
        read_at=read_at,
        tabs=tuple(tabs),
        schema_version=SCHEMA_TWO_TAB_V2,
        workbook_as_of_date=as_of,
        date_source=src,
    )


def _idx(name: str, dm: str, idx_id: str | None = None) -> dict[str, RvValue]:
    row: dict[str, RvValue] = {
        "Index": RvValue(name),
        "Currency": RvValue("USD"),
        "3Y DM": RvValue(Decimal(dm)),
    }
    if idx_id is not None:
        row["Index ID"] = RvValue(idx_id)
    return row


def test_history_policy_default_off_same_day_update_and_purge_preserves_active(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from deploy_workflow import rv_book
    from react_frontend.market import Desk, Options

    r = _row

    def t(y: int, m: int, d: int, h: int = 12) -> datetime:
        return datetime(y, m, d, h, tzinfo=UTC)

    books = [
        _book(date(2026, 9, 30), t(2026, 9, 30), (r(3, "Alpha", "320", figi="BBG000ALPHA1"),)),
        _book(date(2026, 12, 5), t(2026, 12, 5, 10), (r(3, "Alpha", "365", figi="BBG000ALPHA1"),)),
        _book(date(2026, 12, 5), t(2026, 12, 5, 16), (r(3, "Alpha", "368", figi="BBG000ALPHA1"),)),
    ]
    pos = [0]
    tick = [t(2026, 9, 30, 12)]
    xlsx = tmp_path / "rv.xlsx"
    xlsx.write_bytes(b"placeholder")

    def reader(_p: object, *, read_at: datetime | None = None) -> RvBookRead:
        _ = read_at
        out = books[min(pos[0], len(books) - 1)]
        pos[0] += 1
        return out

    monkeypatch.setattr(rv_book, "read_rv_book", reader)
    desk = Desk(tmp_path, clock=lambda: tick[0])
    desk.configure(Options(path=str(xlsx), interval_minutes=15, enabled=True))

    desk.refresh_due()
    s0 = desk.admin_status()
    assert s0["rv_history"]["retain"] is False and s0["rv_history"]["snapshot_count"] == 0
    assert desk.snapshot().book is not None

    pos[0] = 0
    desk.set_retain_history(True)
    for when in (t(2026, 10, 1, 12), t(2026, 12, 5, 10), t(2026, 12, 5, 16)):
        tick[0] = when
        desk.refresh_due()
    s1 = desk.admin_status()
    assert s1["rv_history"]["retain"] is True and s1["rv_history"]["snapshot_count"] == 2
    rev_before = s1["rv_history"]["revision"]

    desk.set_retain_history(False)
    assert desk.admin_status()["rv_history"]["snapshot_count"] == 2

    with sqlite3.connect(tmp_path / "_engine" / "market.sqlite") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2

    desk.purge_history()
    s2 = desk.admin_status()
    assert s2["rv_history"]["snapshot_count"] == 0 and s2["rv_history"]["revision"] > rev_before
    assert desk.snapshot().book is not None and len(desk.snapshot().book.rows()) == 1
    assert Desk(tmp_path).admin_status()["rv_history"]["revision"] == s2["rv_history"]["revision"]


def test_section7_key5_windows_quote_date_read_time_indices_and_median_rating(
    tmp_path: Path,
) -> None:
    from react_frontend.market_history import (
        ensure_history_schema,
        index_series,
        rating_transitions,
        record_snapshot,
        stored_delta,
    )

    def ts(y: int, m: int, d: int, h: int = 12) -> datetime:
        return datetime(y, m, d, h, tzinfo=UTC)

    with sqlite3.connect(tmp_path / "h.sqlite") as db:
        db.row_factory = sqlite3.Row
        ensure_history_schema(db)
        idx1 = (
            _idx("US HY", "310", "JNK_HY"),
            _idx("US HY", "350", "USHY_B"),
            _idx("US HY", "315"),
            _idx("US HY", "355"),
        )
        idx2 = (
            _idx("US HY", "362", "USHY_B"),
            _idx("US HY", "325", "JNK_HY"),
            _idx("US HY", "360"),
            _idx("US HY", "320"),
        )
        snaps = [
            _book(
                date(2026, 9, 30),
                ts(2026, 9, 30),
                (
                    _row(3, "Alpha", "320", figi="BBG000ALPHA1", rating="B1"),
                    _row(4, "Look", "410", figi="BBG000LOOK01", qdate=date(2026, 10, 1)),
                    _row(5, "Beta", "380", figi="BBG000BETA01", rating="B2"),
                    _row(6, "Gamma", "900", figi="BBG000GAMM01", rating="SD"),
                    _row(7, "Fx", "300", figi="BBG000FXFL01", ccy="USD"),
                ),
                indices=idx1,
            ),
            _book(
                date(2026, 11, 13),
                ts(2026, 11, 13),
                (_row(3, "Alpha", "330", figi="BBG000ALPHA1"),),
            ),
            _book(
                date(2026, 11, 16),
                ts(2026, 11, 16),
                (_row(3, "Alpha", "340", figi="BBG000ALPHA1"),),
            ),
            _book(
                date(2026, 11, 21),
                ts(2026, 11, 21),
                (_row(3, "Alpha", "350", figi="BBG000ALPHA1"),),
            ),
            _book(
                date(2026, 11, 27),
                ts(2026, 11, 27),
                (_row(3, "Stale", "450", figi="BBG000STAL01", qdate=date(2026, 11, 28)),),
            ),
            _book(
                date(2026, 12, 5),
                ts(2026, 12, 5, 10),
                (_row(3, "Alpha", "365", figi="BBG000ALPHA1", rating="B2"), _row(4, "Eph", "500")),
            ),
            _book(
                date(2026, 12, 5),
                ts(2026, 12, 5, 16),
                (
                    _row(3, "Alpha", "368", figi="BBG000ALPHA1", rating="B2"),
                    _row(4, "Beta", "405", figi="BBG000BETA01", rating="B3"),
                    _row(5, "Gamma", "950", figi="BBG000GAMM01", rating="D"),
                    _row(6, "Fx", "310", figi="BBG000FXFL01", ccy="EUR"),
                    _row(7, "Eph", "505"),
                ),
                indices=idx2,
            ),
            _book(
                None,
                ts(2026, 12, 6, 9),
                (_row(3, "Alpha", "372", figi="BBG000ALPHA1"),),
                date_source="read_time",
            ),
        ]
        for snap in snaps:
            record_snapshot(db, snap)

        def q(key: str, latest: date, target: date, w: int = 7, p: str = "run_as_of") -> Any:
            return stored_delta(
                db,
                tranche_key=key,
                measure="Mid 3Y DM",
                latest_date=latest,
                target_date=target,
                window_days=w,
                purpose=p,
            )

        d_run = q("figi:BBG000ALPHA1", date(2026, 12, 5), date(2026, 9, 30))
        assert d_run.value == Decimal(48) and d_run.prior_date == date(2026, 9, 30)
        assert q("figi:BBG000FXFL01", date(2026, 12, 5), date(2026, 9, 30)).value is None
        eph = db.execute(
            "SELECT COUNT(*) FROM rv_history_instruments WHERE tranche_key LIKE 'ephemeral:%'"
        ).fetchone()[0]
        assert eph == 0

        d_look = q("figi:BBG000LOOK01", date(2026, 12, 5), date(2026, 9, 30))
        assert (
            d_look.value is None
            and d_look.gap_reason
            and "Quote date after cutoff" in d_look.gap_reason
        )
        d_stale = q("figi:BBG000STAL01", date(2026, 12, 5), date(2026, 12, 5))
        assert d_stale.value is None and d_stale.gap_reason == "No stored RV snapshot in window"
        d_rt = q("figi:BBG000ALPHA1", date(2026, 12, 6), date(2026, 9, 30))
        assert (
            d_rt.value is None
            and d_rt.gap_reason
            and "read-time fallback ineligible" in d_rt.gap_reason.casefold()
        )

        d_1w = q("figi:BBG000ALPHA1", date(2026, 12, 5), date(2026, 11, 20), 4, "rolling")
        assert d_1w.prior_date == date(2026, 11, 16) and d_1w.value == Decimal(28)
        d_gap = q("figi:BBG000ALPHA1", date(2026, 12, 5), date(2026, 11, 10), 7, "rolling")
        assert d_gap.value is None and d_gap.gap_reason == "No stored RV snapshot in window"

        idx = index_series(db, measure="3Y DM")
        assert idx.series["id:JNK_HY"][-1].value == Decimal(325)
        assert idx.series["id:USHY_B"][-1].value == Decimal(362)
        assert any(
            c.reason == "Ambiguous index identity — supply unique Index ID" for c in idx.conflicts
        )

        rt = rating_transitions(
            db, latest_date=date(2026, 12, 5), target_date=date(2026, 9, 30), window_days=7
        )
        assert (rt.upgrades, rt.downgrades, rt.unchanged, rt.matched, rt.total) == (0, 3, 0, 3, 3)
        assert (rt.prior_median_rank, rt.latest_median_rank) == (15, 16)
        assert (rt.prior_median_label, rt.latest_median_label) == ("B2", "B3")

        db.execute("DELETE FROM rv_history_instruments WHERE workbook_as_of_date = '2026-11-16'")
        db.execute("DELETE FROM rv_snapshots WHERE workbook_as_of_date = '2026-11-16'")
        d_7d = q("figi:BBG000ALPHA1", date(2026, 12, 5), date(2026, 11, 20), 7, "rolling")
        assert d_7d.prior_date == date(2026, 11, 13) and d_7d.value == Decimal(38)
