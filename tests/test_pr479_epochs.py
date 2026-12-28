"""PR 479 round 2: pin epochs heal; a different epoch resets the pins."""

from __future__ import annotations

from pathlib import Path
from time import time_ns

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market
from react_frontend.coverage_engine import signal_projection as sp

YEAR_NS = 365 * 86400 * 10**9


def _publish(root: Path, keys: list[str]) -> sp.SignalProjection:
    pub = sp.SignalProjectionPublisher(root)
    ids = [{"library_key": k, "name": k.upper()} for k in keys]
    assert pub.publish_candidate(pub.next_generation(), {"identities": ids})
    proj = sp._load_projection(pub._path)
    assert proj is not None
    return proj


def _apply(desk: market.Desk, proj: sp.SignalProjection) -> None:
    ids = tuple(MarketIssuer(i.library_key, i.name, i.cik) for i in proj.linked_identities)
    desk.update_pinned_signal_identities(ids, generation=proj.generation, epoch=proj.epoch)


def _keys(desk: market.Desk) -> list[str]:
    return [i.key for i in desk.pinned_signal_identities()]


def test_pins_follow_a_new_epoch_after_a_stamp_from_a_clock_that_ran_ahead(
    tmp_path: Path,
) -> None:
    desk = market.Desk(tmp_path)
    ahead = f"{time_ns() + YEAR_NS:020d}-{'0' * 32}"  # an epoch stamped a year ahead
    desk.update_pinned_signal_identities((MarketIssuer("k-old", "Old"),), generation=1, epoch=ahead)
    sp.projection_path(tmp_path).unlink(missing_ok=True)
    second = _publish(tmp_path, ["k-new"])
    assert second.epoch != ahead
    _apply(desk, second)
    assert _keys(desk) == ["k-new"]
    assert [i.key for i in market.Desk(tmp_path).pinned_signal_identities()] == ["k-new"]


def test_pins_follow_a_restored_projection_file_and_back(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    path = sp.projection_path(tmp_path)
    first = _publish(tmp_path, ["k-a"])
    _apply(desk, first)
    backup = path.read_bytes()
    path.unlink()
    _apply(desk, _publish(tmp_path, ["k-b"]))
    assert _keys(desk) == ["k-b"]
    path.write_bytes(backup)
    restored = _publish(tmp_path, ["k-c"])
    assert restored.epoch == first.epoch
    _apply(desk, restored)
    assert _keys(desk) == ["k-c"]


def test_a_stale_update_after_a_newer_epoch_heals_at_the_next_fresh_read(
    tmp_path: Path,
) -> None:
    desk = market.Desk(tmp_path)
    old = (MarketIssuer("k-old", "Old"),)
    new = (MarketIssuer("k-new", "New"),)
    desk.update_pinned_signal_identities(new, generation=1, epoch="epoch-new")
    desk.update_pinned_signal_identities(old, generation=9, epoch="epoch-old")  # a late stale call
    desk.update_pinned_signal_identities(new, generation=1, epoch="epoch-new")  # next fresh read
    assert _keys(desk) == ["k-new"]
