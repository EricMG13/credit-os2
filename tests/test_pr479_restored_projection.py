"""PR 479 round 2: a restored older Signal projection (same epoch, lower generation, fresher
file) replaces the pins; a stale late result (an older file's stamp) still does not."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market
from react_frontend.coverage_engine import signal_projection as sp

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
EPOCH = "epoch-a"


def _body(generation: int) -> str:
    key = f"issuer{generation}"
    return json.dumps(
        {
            "generation": generation,
            "publishedAt": NOW.isoformat(),
            "epoch": EPOCH,
            "news": {},
            "identities": [{"library_key": key, "name": key.title()}],
        }
    )


def _write(root: Path, body: str, *, mtime: float | None = None) -> None:
    """Publish or restore the way a tool does: a new file renamed over the old one."""
    path = sp.projection_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    if mtime is not None:
        os.utime(tmp, (mtime, mtime))
    os.replace(tmp, path)
    time.sleep(0.02)  # the file times tick coarsely; keep two writes apart


def _follow(root: Path, desk: market.Desk, reader: sp.SignalProjectionReader) -> list[str]:
    sp.issuer_identities_with_pin(
        None,
        signal_root=root,
        market_desk=desk,
        signal_reader=reader,
        projection_path=sp.projection_path(root),
    )
    return [i.key for i in desk.pinned_signal_identities()]


def _generation(reader: sp.SignalProjectionReader, root: Path) -> int:
    result = reader.read(sp.projection_path(root))
    assert result.projection is not None
    return result.projection.generation


def _restore_case(tmp_path: Path, *, keep_mtime: bool) -> None:
    _write(tmp_path, _body(5))
    old_mtime = sp.projection_path(tmp_path).stat().st_mtime
    with (
        closing(market.Desk(tmp_path, lambda: NOW)) as desk,
        closing(sp.SignalProjectionReader()) as reader,
    ):
        assert _follow(tmp_path, desk, reader) == ["issuer5"]
        _write(tmp_path, _body(6))
        assert _follow(tmp_path, desk, reader) == ["issuer6"]
        _write(tmp_path, _body(5), mtime=old_mtime if keep_mtime else None)
        assert _generation(reader, tmp_path) == 5
        assert _follow(tmp_path, desk, reader) == ["issuer5"]


def test_a_restored_older_projection_replaces_the_pins(tmp_path: Path) -> None:
    _restore_case(tmp_path, keep_mtime=False)


def test_a_restore_that_keeps_the_old_mtime_still_replaces_the_pins(tmp_path: Path) -> None:
    _restore_case(tmp_path, keep_mtime=True)


def test_a_stale_late_update_does_not_replace_newer_pins(tmp_path: Path) -> None:
    _write(tmp_path, _body(5))
    stale = sp._load_projection(sp.projection_path(tmp_path))
    _write(tmp_path, _body(6))
    fresh = sp._load_projection(sp.projection_path(tmp_path))
    assert stale is not None and fresh is not None
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        for proj in (fresh, stale):
            desk.update_pinned_signal_identities(
                (MarketIssuer(proj.linked_identities[0].library_key, "X"),),
                generation=proj.generation,
                epoch=proj.epoch,
                file_stamp=proj.file_stamp,
            )
        assert [i.key for i in desk.pinned_signal_identities()] == ["issuer6"]
        with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
            stored = db.execute("SELECT generation FROM pinned_signal_state").fetchone()[0]
        assert stored == 6


def test_a_stale_older_ticket_read_never_wins_the_reader(tmp_path: Path) -> None:
    _write(tmp_path, _body(6))
    with closing(sp.SignalProjectionReader()) as reader:
        assert _generation(reader, tmp_path) == 6
        old = sp._load_projection(sp.projection_path(tmp_path))
        assert old is not None
        _write(tmp_path, _body(5))
        late = reader.read(sp.projection_path(tmp_path), reader_fn=lambda _p: old)
        assert late.projection is not None and late.projection.generation == 6


def test_a_lower_generation_without_a_stamp_is_refused(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        desk.update_pinned_signal_identities(
            (MarketIssuer("new", "New"),), generation=6, epoch=EPOCH, file_stamp=(5, 5)
        )
        desk.update_pinned_signal_identities(
            (MarketIssuer("old", "Old"),), generation=5, epoch=EPOCH
        )
        desk.update_pinned_signal_identities(
            (MarketIssuer("old", "Old"),), generation=5, epoch=EPOCH, file_stamp=(0, 0)
        )
        assert [i.key for i in desk.pinned_signal_identities()] == ["new"]


def test_a_store_without_the_stamp_columns_is_brought_to_shape(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        desk.update_pinned_signal_identities(
            (MarketIssuer("a", "A"),), generation=7, epoch=EPOCH, file_stamp=(9, 3)
        )
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
        db.execute("ALTER TABLE pinned_signal_state DROP COLUMN restored")
        db.execute("ALTER TABLE pinned_signal_state DROP COLUMN file_ctime_ns")
        db.execute("ALTER TABLE pinned_signal_state DROP COLUMN file_ino")
        db.commit()
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        assert [i.key for i in desk.pinned_signal_identities()] == ["a"]
        desk.update_pinned_signal_identities(
            (MarketIssuer("b", "B"),), generation=8, epoch=EPOCH, file_stamp=(10, 3)
        )
        assert [i.key for i in desk.pinned_signal_identities()] == ["b"]
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
        row = db.execute(
            "SELECT generation, epoch, file_ctime_ns, file_ino FROM pinned_signal_state"
        ).fetchone()
    assert tuple(row) == (8, EPOCH, 10, 3)
