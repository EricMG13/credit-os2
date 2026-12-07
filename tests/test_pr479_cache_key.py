"""PR 479 round 2: the coverage snapshot key moves with the projection epoch and the stored pins."""

from __future__ import annotations

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine import signal_projection as sp
from react_frontend.coverage_engine.authz import Principal
from react_frontend.market import Desk

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
LOCAL = Principal(None, "local_user")
IDS = {"identities": [{"library_key": "acme", "name": "Amber Field Lux Sarl"}]}


def _revision(deps: live.LiveDeps) -> str:
    with closing(live.SignalProjectionReader()) as reader:
        return live.build_snapshot_key(deps, LOCAL, reader).signal_store_revision


def _deps(root: Path, desk: Desk | None) -> live.LiveDeps:
    return live.LiveDeps(Layout(root), desk, root, clock=lambda: NOW)


def _publish(root: Path, generation: int, epoch: str = "epoch-a") -> None:
    path = sp.projection_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "generation": generation,
                "publishedAt": NOW.isoformat(),
                "epoch": epoch,
                "news": {},
                **IDS,
            }
        ),
        encoding="utf-8",
    )


def test_same_generation_with_a_new_epoch_changes_the_key(tmp_path: Path) -> None:
    deps = _deps(tmp_path, None)
    _publish(tmp_path, 3)
    first = _revision(deps)
    _publish(tmp_path, 3, "epoch-b")
    assert _revision(deps) != first


def test_changed_stored_pins_change_the_key_and_unchanged_pins_do_not(tmp_path: Path) -> None:
    _publish(tmp_path, 3)
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        deps = _deps(tmp_path, desk)
        acme = (MarketIssuer("acme", "Acme"),)
        desk.update_pinned_signal_identities(acme, generation=3, epoch="e1")
        assert desk.pinned_signal_identities()  # warm
        before = _revision(deps)
        assert _revision(deps) == before
        beta = (MarketIssuer("beta", "Beta"),)
        desk.update_pinned_signal_identities(beta, generation=3, epoch="e2")
        assert _revision(deps) != before


def test_disabled_signal_keeps_the_disabled_revision(tmp_path: Path) -> None:
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        deps = live.LiveDeps(Layout(tmp_path), desk, None, clock=lambda: NOW)
        assert _revision(deps) == "disabled"
