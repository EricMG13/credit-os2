"""Coverage restores keep the accepted Signal file and persisted market pins aligned."""

import os
import shutil
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import sleep
from types import SimpleNamespace

import pytest

from deploy_workflow.inbox.layout import Layout
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine import signal_projection as signal
from react_frontend.coverage_engine.authz import Principal
from react_frontend.market import Desk

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
LOCAL = Principal(None, "local_user")
OLDER = {"identities": [{"library_key": "older", "name": "Older issuer"}]}
NEWER = {"identities": [{"library_key": "newer", "name": "Newer issuer"}]}


def _restore(backup: Path, path: Path) -> None:
    previous = path.stat().st_ctime_ns
    sleep(0.02)
    os.replace(backup, path)
    assert path.stat().st_ctime_ns > previous


def _stored_pins(root: Path) -> list[str]:
    with closing(Desk(root, lambda: NOW)) as observer:
        return [pin.key for pin in observer.pinned_signal_identities()]


def test_replaced_open_file_cannot_change_accepted_projection_or_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = signal.projection_path(tmp_path)
    backup = tmp_path / "older.json"
    publisher = signal.SignalProjectionPublisher(tmp_path)
    assert publisher.publish_candidate(5, OLDER)
    shutil.copy2(path, backup)
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        service, reader = live.make_coverage_service(
            live.LiveDeps(Layout(tmp_path), desk, tmp_path)
        )
        with closing(reader):
            service.meta(LOCAL)
            assert _stored_pins(tmp_path) == ["older"]
            assert publisher.publish_candidate(6, NEWER)
            decode = signal.json.loads

            def restore_before_decode(raw: bytes) -> object:
                if backup.exists():
                    _restore(backup, path)
                return decode(raw)

            with monkeypatch.context() as patch:
                patch.setattr(signal, "json", SimpleNamespace(loads=restore_before_decode))
                service.meta(LOCAL)
            accepted = reader.read(path, deadline_s=0).projection
            assert accepted is not None
            assert (accepted.generation, _stored_pins(tmp_path)) == (5, ["older"])


def test_resident_snapshot_repins_and_keeps_the_same_revision(tmp_path: Path) -> None:
    path = signal.projection_path(tmp_path)
    older, newer = tmp_path / "older.json", tmp_path / "newer.json"
    publisher = signal.SignalProjectionPublisher(tmp_path)
    assert publisher.publish_candidate(5, OLDER)
    shutil.copy2(path, older)
    with closing(Desk(tmp_path, lambda: NOW)) as desk:
        deps = live.LiveDeps(Layout(tmp_path), desk, tmp_path, clock=lambda: NOW)
        service, reader = live.make_coverage_service(deps)
        with closing(reader):
            service.meta(LOCAL)
            assert publisher.publish_candidate(6, NEWER)
            shutil.copy2(path, newer)
            revision = service.meta(LOCAL)["snapshotRevision"]
            assert _stored_pins(tmp_path) == ["newer"]
            _restore(older, path)
            service.meta(LOCAL)
            assert _stored_pins(tmp_path) == ["older"]
            _restore(newer, path)
            reapplied = service.meta(LOCAL)["snapshotRevision"]
            assert _stored_pins(tmp_path) == ["newer"]
            assert reapplied == service.meta(LOCAL)["snapshotRevision"] == revision
